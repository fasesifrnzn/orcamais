import json
import os
from datetime import datetime
from decimal import Decimal
from pathlib import Path
import requests

from app import db
from app.models import ConferenciaPortal, Documento, EmpenhoImpactado, EmpenhoMovimento

class PortalConsolidadoService:
    """Fonte consolidada para fechamento.

    A versão de homologação usa o snapshot conhecido da consulta do Portal.
    A classe já aceita uma URL JSON configurável para substituir o snapshot
    por uma consulta viva sem alterar a regra de prioridade.
    """
    def __init__(self, ug, gestao):
        self.ug = str(ug)
        self.gestao = str(gestao)
        self.mode = os.getenv("PORTAL_CONSOLIDADO_MODE", "snapshot").lower()
        self.url = os.getenv("PORTAL_CONSOLIDADO_URL", "").strip()
        self.snapshot_path = Path(os.getenv("PORTAL_CONSOLIDADO_SNAPSHOT", "config/portal_referencia_2026.json"))

    @staticmethod
    def money(v):
        if v in (None, "", "-"):
            return Decimal("0")
        if isinstance(v, (int, float, Decimal)):
            return Decimal(str(v))
        s = str(v).replace("R$", "").replace(" ", "")
        if "," in s:
            s = s.replace(".", "").replace(",", ".")
        try:
            return Decimal(s)
        except Exception:
            return Decimal("0")

    def _snapshot(self):
        if not self.snapshot_path.exists():
            raise RuntimeError(f"Snapshot do Portal não encontrado: {self.snapshot_path}")
        with self.snapshot_path.open(encoding="utf-8") as f:
            data = json.load(f)
        return data.get(self.ug, data.get("default", {}))

    def _live(self, inicio, fim):
        if not self.url:
            raise RuntimeError("PORTAL_CONSOLIDADO_URL não configurada para modo live.")
        r = requests.get(self.url, params={
            "ug": self.ug, "gestao": self.gestao,
            "inicio": inicio.strftime("%d/%m/%Y"), "fim": fim.strftime("%d/%m/%Y"),
        }, timeout=60, headers={"Accept": "application/json"})
        r.raise_for_status()
        payload = r.json()
        if isinstance(payload, dict) and "meses" in payload:
            return payload
        if isinstance(payload, list):
            return {"meses": {str(x["mes"]): x for x in payload}}
        raise RuntimeError("Resposta da fonte consolidada do Portal não possui o formato esperado.")

    def obter(self, inicio, fim):
        if self.mode == "live":
            return self._live(inicio, fim), "live"
        return self._snapshot(), "snapshot_homologacao"

    def _api_mes(self, mes):
        ano, numero = map(int, mes.split("-"))
        ini = __import__("datetime").date(ano, numero, 1)
        import calendar
        fim = __import__("datetime").date(ano, numero, calendar.monthrange(ano, numero)[1])

        emp = Decimal("0")
        liq = Decimal("0")
        pago = Decimal("0")
        rp = Decimal("0")

        movs = EmpenhoMovimento.query.filter(
            EmpenhoMovimento.ug == self.ug,
            EmpenhoMovimento.gestao == self.gestao,
            EmpenhoMovimento.data_operacao >= ini,
            EmpenhoMovimento.data_operacao <= fim,
        ).all()
        for m in movs:
            op = str(m.operacao or "").upper()
            val = self.money(m.valor)
            if op in ("INCLUSAO", "REFORCO"):
                emp += val
            elif any(x in op for x in ("ANUL", "CANCEL", "ESTORNO", "REDUCAO", "REDUÇÃO")):
                emp -= val

        docs = Documento.query.filter(
            Documento.ug == self.ug,
            Documento.gestao == self.gestao,
            Documento.data_emissao >= ini,
            Documento.data_emissao <= fim,
            Documento.fase.in_([2, 3]),
        ).all()
        for d in docs:
            for i in d.impactos:
                if i.fase == 2:
                    liq += self.money(i.valor_liquidado)
                elif i.fase == 3:
                    pago += self.money(i.valor_pago)
                    rp += self.money(i.valor_rp_pago)
        return {"empenhado": emp, "liquidado": liq, "pago_2026": pago, "rp_pago": rp}

    def conferir(self, inicio, fim):
        portal, modo = self.obter(inicio, fim)
        meses_portal = portal.get("meses", portal) if isinstance(portal, dict) else {}
        resultados = []
        cur = inicio.replace(day=1)
        import calendar
        while cur <= fim:
            mes = cur.strftime("%Y-%m")
            p = meses_portal.get(mes) if isinstance(meses_portal, dict) else None
            api = self._api_mes(mes)
            # Só compara quando existe uma linha consolidada do Portal.
            # Ausência no snapshot não significa valor zero: nesse caso o mês
            # continua sendo fechado pela API até que a fonte Portal seja carregada.
            if not p:
                resultados.append({
                    "mes": mes, "api": {k: float(v) for k,v in api.items()},
                    "portal": None, "final": {k: float(v) for k,v in api.items()},
                    "origem": {k: "API" for k in api}, "diferenca": None,
                })
                cur = (cur.replace(day=28) + __import__("datetime").timedelta(days=4)).replace(day=1)
                continue
            # Se o período solicitado começa/termina no meio do mês, não
            # compara o mês completo do Portal com uma janela parcial.
            import calendar
            mes_inicio = cur
            mes_fim = cur.replace(day=calendar.monthrange(cur.year, cur.month)[1])
            if inicio > mes_inicio or fim < mes_fim:
                resultados.append({
                    "mes": mes, "api": {k: float(v) for k,v in api.items()},
                    "portal": {k: float(self.money(p.get(k, 0))) for k in ("empenhado", "liquidado", "pago_2026", "rp_pago")},
                    "final": {k: float(v) for k,v in api.items()},
                    "origem": {k: "API" for k in api}, "diferenca": None,
                    "observacao": "Mês parcial; comparação Portal não aplicada."
                })
                cur = (cur.replace(day=28) + __import__("datetime").timedelta(days=4)).replace(day=1)
                continue
            pv = {
                "empenhado": self.money(p.get("empenhado", p.get("Empenhado", 0))),
                "liquidado": self.money(p.get("liquidado", p.get("Liquidado", 0))),
                "pago_2026": self.money(p.get("pago_2026", p.get("Pago 2026", p.get("pago", 0)))),
                "rp_pago": self.money(p.get("rp_pago", p.get("RP Pago", p.get("rp", 0)))),
            }
            final = {}
            origem = {}
            for campo in ("empenhado", "liquidado", "pago_2026", "rp_pago"):
                if abs(api[campo] - pv[campo]) > Decimal("0.01"):
                    final[campo] = pv[campo]
                    origem[campo] = "PORTAL"
                else:
                    final[campo] = api[campo]
                    origem[campo] = "API"
            resultados.append({"mes": mes, "api": {k: float(v) for k,v in api.items()}, "portal": {k: float(v) for k,v in pv.items()}, "final": {k: float(v) for k,v in final.items()}, "origem": origem, "diferenca": {k: float(api[k]-pv[k]) for k in api}})
            cur = (cur.replace(day=28) + __import__("datetime").timedelta(days=4)).replace(day=1)

        for r in resultados:
            obj = ConferenciaPortal.query.filter_by(ug=self.ug, gestao=self.gestao, mes=r["mes"]).first()
            if obj is None:
                obj = ConferenciaPortal(ug=self.ug, gestao=self.gestao, mes=r["mes"])
                db.session.add(obj)
            obj.empenhado_api = r["api"]["empenhado"]
            obj.liquidado_api = r["api"]["liquidado"]
            obj.pago_api = r["api"]["pago_2026"]
            obj.rp_api = r["api"]["rp_pago"]
            obj.empenhado_portal = r["portal"]["empenhado"]
            obj.liquidado_portal = r["portal"]["liquidado"]
            obj.pago_portal = r["portal"]["pago_2026"]
            obj.rp_portal = r["portal"]["rp_pago"]
            obj.empenhado_final = r["final"]["empenhado"]
            obj.liquidado_final = r["final"]["liquidado"]
            obj.pago_final = r["final"]["pago_2026"]
            obj.rp_final = r["final"]["rp_pago"]
            obj.origem_empenhado = r["origem"]["empenhado"]
            obj.origem_liquidado = r["origem"]["liquidado"]
            obj.origem_pago = r["origem"]["pago_2026"]
            obj.origem_rp = r["origem"]["rp_pago"]
            obj.consultado_em = datetime.utcnow()
            obj.fonte = "Portal da Transparência"
            obj.modo = modo
            obj.observacao = "Quando API e Portal divergem, o valor consolidado do Portal é usado como valor final. O valor original da API é preservado para auditoria."
        db.session.commit()
        return {"modo": modo, "fonte": "Portal da Transparência", "meses": resultados, "consultado_em": datetime.utcnow().isoformat()}
