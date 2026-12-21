import json
from datetime import datetime, date, timedelta
import hashlib
import calendar
from decimal import Decimal

from app import db
from app.models import Documento, EmpenhoImpactado, Importacao, DiaImportado, EmpenhoMovimento, ConferenciaPortal, ExecucaoPortalMensal
from app.services.portal_transparencia_service import PortalTransparenciaService
from app.services.portal_consolidado_service import PortalConsolidadoService
from app.services.portal_aberto_service import PortalAbertoService

FASE_EMPENHO = 1
FASE_LIQUIDACAO = 2
FASE_PAGAMENTO = 3

class ExecucaoService:

    def __init__(self, ug=None, gestao=None):
        self.portal = PortalTransparenciaService(ug=ug, gestao=gestao)

    def diagnostico_api(self, data, fase=1):
        return self.portal.diagnostico(data, fase)

    def diagnostico_tres_fases(self, data):
        return self.portal.diagnostico_tres_fases(data)

    @staticmethod
    def pick(data, *names, default=None):
        """Obtém um campo tolerando diferenças de capitalização da API.

        Ex.: o Portal pode retornar `codigoUg`, enquanto o código interno
        usa `codigoUG`. A comparação normalizada evita que o fallback para
        `ug` capture acidentalmente o número do documento SIAFI.
        """
        if not isinstance(data, dict):
            return default

        # Primeiro, correspondência exata.
        for name in names:
            if name in data and data[name] is not None:
                return data[name]

        # Depois, correspondência case-insensitive.
        normalized = {str(k).lower(): v for k, v in data.items()}
        for name in names:
            key = str(name).lower()
            if key in normalized and normalized[key] is not None:
                return normalized[key]

        return default

    @staticmethod
    def money(value):
        if value is None or value == "":
            return Decimal("0")
        if isinstance(value, (int, float, Decimal)):
            return Decimal(str(value))

        value = str(value).strip().replace("R$", "")
        value = value.replace(".", "").replace(",", ".")

        try:
            return Decimal(value)
        except Exception:
            return Decimal("0")

    @staticmethod
    def parse_date(value):
        if not value:
            return None

        value = str(value)[:10]

        for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
            try:
                return datetime.strptime(value, fmt).date()
            except ValueError:
                pass

        return None

    @staticmethod
    def tipo_fornecedor(codigo):
        c = "".join(ch for ch in str(codigo or "") if ch.isdigit())
        if len(c) == 14:
            return "Pessoa Jurídica"
        if len(c) == 11:
            return "Pessoa Física"
        if c:
            return "Outro/Não identificado"
        return "Não informado"

    @classmethod
    def categoria_gerencial(cls, row):
        texto = " ".join(str(cls.pick(row, k, default="") or "") for k in (
            "descricao", "descricaoDocumento", "observacao", "planoOrcamentario", "acao", "elementoDespesa"
        )).lower()
        if any(k in texto for k in ("assistencia estudantil", "assistência estudantil", "auxilio permanencia", "auxílio permanência", "auxilio transporte", "auxílio transporte")):
            return "Assistência Estudantil"
        if any(k in texto for k in ("capacitacao", "capacitação", "curso de capacitação", "treinamento de servidor")):
            return "Capacitação"
        grupo = str(cls.pick(row, "grupoDespesa", "grupoDespesaCodigo", "grupo", "categoria", default="") or "")
        if grupo.startswith("4"):
            return "Capital"
        if grupo.startswith("3"):
            return "Custeio"
        return "Outros"

    def construir_documento(self, row, fase):
        # Na resposta real do Portal, o identificador SIAFI vem em
        # `documento`. Não priorizar campos genéricos como `ug`/`codigo`,
        # pois alguns payloads possuem aliases com semântica diferente.
        codigo = self.pick(
            row,
            "documento",
            "codigoDocumento",
            "codigoDocumentoSiafi",
            "codigo",
            "documentoResumido",
            "id",
        )

        if codigo is None:
            return None

        return Documento(
            codigo=str(codigo),
            fase=fase,
            data_emissao=self.parse_date(
                self.pick(row, "dataEmissao", "data", "dataDocumento")
            ),
            # A consulta já foi filtrada pela UG do campus selecionado.
            # Portanto, a UG do registro deve vir da configuração da consulta,
            # e não de campos genéricos do payload (como `ug`), que podem
            # representar outro identificador no retorno da API.
            ug=str(self.portal.ug),
            gestao=str(self.portal.gestao),
            numero_documento=str(
                self.pick(row, "numeroDocumento", "numero", "documentoResumido", "documento", default="")
            ),
            favorecido=str(
                self.pick(
                    row,
                    "codigoFavorecido",
                    "favorecido",
                    default="",
                )
            ),
            favorecido_nome=str(
                self.pick(
                    row,
                    "nomeFavorecido",
                    "favorecidoNome",
                    "favorecido",
                    default="",
                )
            ),
            descricao=str(
                self.pick(
                    row,
                    "descricao",
                    "descricaoDocumento",
                    "observacao",
                    default="",
                )
            ),
            grupo_despesa=str(
                self.pick(
                    row,
                    "grupoDespesa",
                    "grupoDespesaCodigo",
                    "grupo",
                    "categoria",
                    default="",
                )
            ),
            elemento_despesa=str(
                self.pick(
                    row,
                    "elementoDespesa",
                    "elementoDespesaCodigo",
                    "elemento",
                    default="",
                )
            ),
            modalidade_aplicacao=str(
                self.pick(row, "modalidadeAplicacao", "modalidade", default="")
            ),
            plano_orcamentario=str(
                self.pick(row, "planoOrcamentario", default="")
            ),
            acao=str(self.pick(row, "acao", default="")),
            funcao=str(self.pick(row, "funcao", default="")),
            subfuncao=str(self.pick(row, "subfuncao", default="")),
            tipo_despesa=str(self.pick(row, "tipoDespesa", "tipo", "categoria", default="") or ""),
            natureza_despesa=str(self.pick(row, "naturezaDespesa", "natureza", default="") or ""),
            contrato=str(self.pick(row, "numeroContrato", "contrato", "contratoNumero", default="") or ""),
            tipo_fornecedor=self.tipo_fornecedor(self.pick(row, "codigoFavorecido", "favorecido", default="")),
            processo=str(self.pick(row, "numeroProcesso", "processo", default="") or ""),
            categoria_gerencial=self.categoria_gerencial(row),
            valor=self.money(
                self.pick(
                    row,
                    "valor",
                    "valorDocumento",
                    "valorDespesa",
                    "valorEmpenhado",
                    "valorLiquidado",
                    "valorPago",
                    default=0,
                )
            ),
            raw_json=row,
        )

    def salvar_documento(self, obj):
        existente = db.session.get(
            Documento,
            (obj.codigo, obj.fase),
        )

        if existente:
            for campo in (
                "data_emissao",
                "ug",
                "gestao",
                "numero_documento",
                "favorecido",
                "favorecido_nome",
                "descricao",
                "grupo_despesa",
                "elemento_despesa",
                "modalidade_aplicacao",
                "plano_orcamentario",
                "acao",
                "funcao",
                "subfuncao",
                "tipo_despesa",
                "natureza_despesa",
                "contrato",
                "tipo_fornecedor",
                "processo",
                "categoria_gerencial",
                "valor",
                "raw_json",
            ):
                setattr(existente, campo, getattr(obj, campo))

            return existente

        db.session.add(obj)
        return obj

    def _chave_impacto(self, documento, fase, dados):
        """Gera uma chave idempotente para a linha real retornada pela API."""
        material = json.dumps({
            "codigo_documento": str(documento.codigo),
            "fase": int(fase),
            "raw": dados,
        }, ensure_ascii=False, sort_keys=True, default=str)
        return hashlib.sha256(material.encode("utf-8")).hexdigest()

    def salvar_impactos(self, documento, fase):
        # Reimportar um documento deve refletir exatamente o retorno atual da
        # API. Remove os impactos antigos desse documento antes de reconstruí-los,
        # evitando que alterações posteriores da API sejam somadas novamente.
        EmpenhoImpactado.query.filter_by(
            codigo_documento=documento.codigo, fase=fase
        ).delete(synchronize_session=False)
        db.session.flush()

        total = 0
        pagina = 1

        while True:
            rows = self.portal.empenhos_impactados(
                documento.codigo,
                fase,
                pagina,
            )

            if isinstance(rows, dict):
                rows = rows.get("data", rows.get("results", []))

            if not rows:
                break

            for item in rows:
                # A resposta real do endpoint vem como {"item": {...}}.
                # O parser anterior lia o envelope e, por isso, perdia os
                # campos `empenho`, `valorLiquidado`, `valorPago` e
                # `valorRestoPago`.
                dados = item.get("item") if isinstance(item, dict) and isinstance(item.get("item"), dict) else item

                empenho_codigo = self.pick(
                    dados,
                    "codigoEmpenho",
                    "empenho",
                    "codigoDocumentoEmpenho",
                    "codigo",
                )

                if not empenho_codigo:
                    continue

                chave = self._chave_impacto(documento, fase, dados)
                impacto = EmpenhoImpactado.query.filter_by(chave=chave).first()

                if impacto is None:
                    impacto = EmpenhoImpactado(
                        chave=chave,
                        codigo_documento=documento.codigo,
                        fase=fase,
                        empenho_codigo=str(empenho_codigo),
                    )
                    db.session.add(impacto)

                valor_liquidado = self.money(self.pick(dados, "valorLiquidado", default=0))
                valor_pago = self.money(self.pick(dados, "valorPago", default=0))
                valor_rp_pago = self.money(self.pick(dados, "valorRestoPago", default=0))

                impacto.valor_liquidado = valor_liquidado
                impacto.valor_pago = valor_pago
                impacto.valor_rp_pago = valor_rp_pago

                # Compatibilidade: valor representa o valor principal da fase.
                if fase == FASE_LIQUIDACAO:
                    impacto.valor = valor_liquidado
                elif fase == FASE_PAGAMENTO:
                    impacto.valor = valor_pago + valor_rp_pago
                else:
                    impacto.valor = self.money(self.pick(dados, "valor", "valorImpactado", default=0))

                impacto.raw_json = item
                total += 1

            if len(rows) < 15:
                break

            pagina += 1

        return total

    def _extrair_rows(self, payload):
        if isinstance(payload, dict):
            rows = payload.get("data", payload.get("results", []))
        else:
            rows = payload if isinstance(payload, list) else []
        return rows if isinstance(rows, list) else []

    def salvar_historico_empenho(self, documento):
        """Busca itens e histórico diretamente na API e persiste os movimentos.

        A listagem /despesas/documentos pode apresentar um empenho pela data da
        última alteração. O histórico, por sua vez, preserva as operações e suas
        datas originais. É ele que alimenta o Empenhado mensal.
        """
        codigo = str(documento.codigo)
        movimentos = 0
        pagina_itens = 1

        while True:
            rows_itens = self._extrair_rows(self.portal.itens_empenho(codigo, pagina_itens))
            if not rows_itens:
                break

            for item in rows_itens:
                dados = item.get("item") if isinstance(item, dict) and isinstance(item.get("item"), dict) else item
                if not isinstance(dados, dict):
                    continue
                sequencial = self.pick(dados, "sequencial", "sequencialItem", default=None)
                if sequencial in (None, ""):
                    continue

                pagina_hist = 1
                while True:
                    rows_hist = self._extrair_rows(self.portal.historico_item_empenho(codigo, sequencial, pagina_hist))
                    if not rows_hist:
                        break

                    for movimento in rows_hist:
                        if not isinstance(movimento, dict):
                            continue
                        data_operacao = self.parse_date(self.pick(movimento, "data", "dataOperacao", default=None))
                        if not data_operacao:
                            continue
                        operacao = str(self.pick(movimento, "operacao", "tipoOperacao", default="") or "").strip().upper()

                        # O Portal pode retornar valorTotal claramente inconsistente.
                        # Preservamos o valor bruto e, quando a divergência entre
                        # valorTotal e quantidade x valorUnitario é material, usamos
                        # a aproximação calculada para a execução e sinalizamos o NE.
                        valor_api = self.money(self.pick(movimento, "valorTotal", "valor", "valorOperacao", default=0))
                        quantidade = self.money(self.pick(movimento, "quantidade", default=0))
                        valor_unitario = self.money(self.pick(movimento, "valorUnitario", default=0))
                        valor_calculado = (quantidade * valor_unitario) if quantidade and valor_unitario else None
                        divergente = False
                        valor_aproximado = False
                        valor = valor_api
                        if valor_calculado is not None and valor_calculado > 0:
                            diferenca = abs(valor_api - valor_calculado)
                            limite = max(Decimal("1.00"), abs(valor_calculado) * Decimal("0.01"))
                            if diferenca > limite:
                                valor = valor_calculado.quantize(Decimal("0.01"))
                                divergente = True
                                valor_aproximado = True

                        # A chave inclui o payload para evitar colisões quando a
                        # API possui duas operações idênticas no mesmo dia.
                        material = json.dumps({
                            "ug": self.portal.ug, "gestao": self.portal.gestao,
                            "empenho": codigo, "sequencial": str(sequencial),
                            "data": data_operacao.isoformat(), "operacao": operacao,
                            "valor": str(valor), "raw": movimento,
                        }, ensure_ascii=False, sort_keys=True, default=str)
                        chave = hashlib.sha256(material.encode("utf-8")).hexdigest()
                        existente = EmpenhoMovimento.query.filter_by(chave=chave).first()
                        if existente is None:
                            db.session.add(EmpenhoMovimento(
                                chave=chave, ug=str(self.portal.ug), gestao=str(self.portal.gestao),
                                empenho_codigo=codigo,
                                numero_documento=str(documento.numero_documento or documento.codigo),
                                data_operacao=data_operacao, operacao=operacao, valor=valor,
                                valor_api=valor_api, valor_calculado=valor_calculado,
                                divergente=divergente, valor_aproximado=valor_aproximado,
                                raw_json=movimento,
                            ))
                            movimentos += 1
                        else:
                            existente.valor = valor
                            existente.valor_api = valor_api
                            existente.valor_calculado = valor_calculado
                            existente.divergente = divergente
                            existente.valor_aproximado = valor_aproximado
                            existente.raw_json = movimento

                    if len(rows_hist) < 15:
                        break
                    pagina_hist += 1

            if len(rows_itens) < 15:
                break
            pagina_itens += 1

        return movimentos

    def _dia_tem_documentos_no_banco(self, fase, data):
        return db.session.query(Documento.codigo).filter(
            Documento.ug == str(self.portal.ug),
            Documento.gestao == str(self.portal.gestao),
            Documento.fase == fase,
            Documento.data_emissao == data,
        ).first() is not None

    def _dia_processado_com_dados(self, registro, fase, data):
        if registro is None:
            return False

        # Registros antigos podem não possuir as contagens novas. Sempre
        # confirma a existência real dos documentos no banco antes de pular.
        quantidade_registrada = int(getattr(registro, "documentos", 0) or 0)
        tem_documentos = quantidade_registrada > 0 or self._dia_tem_documentos_no_banco(fase, data)

        # Uma consulta concluída sem resultados também é um resultado válido.
        # Antes, dias vazios nunca eram considerados processados e eram
        # consultados novamente em toda importação, multiplicando milhares
        # de chamadas desnecessárias em uma carga multicampi.
        if not tem_documentos:
            return True

        # Na fase 1, cada empenho descoberto precisa ter seu histórico salvo.
        # Isso permite reprocessar bases antigas da 0.5.14, que só possuíam o
        # valor vigente do documento.
        if fase == FASE_EMPENHO:
            docs = db.session.query(Documento.codigo).filter(
                Documento.ug == str(self.portal.ug),
                Documento.gestao == str(self.portal.gestao),
                Documento.fase == fase,
                Documento.data_emissao == data,
            ).all()
            if not docs:
                return False
            codigos = [x[0] for x in docs]
            qtd_movimentos = db.session.query(EmpenhoMovimento.empenho_codigo).filter(
                EmpenhoMovimento.ug == str(self.portal.ug),
                EmpenhoMovimento.gestao == str(self.portal.gestao),
                EmpenhoMovimento.empenho_codigo.in_(codigos),
            ).distinct().count()
            return qtd_movimentos >= len(codigos)

        # Liquidação e pagamento dependem do vínculo com o empenho para o
        # detalhamento e, no pagamento, para separar 2026 de Restos a Pagar.
        # Se uma versão anterior marcou o dia mas não trouxe os impactos, a
        # próxima importação deve reconsultá-lo.
        if fase in (FASE_LIQUIDACAO, FASE_PAGAMENTO):
            docs = db.session.query(Documento.codigo).filter(
                Documento.ug == str(self.portal.ug),
                Documento.gestao == str(self.portal.gestao),
                Documento.fase == fase,
                Documento.data_emissao == data,
            ).all()
            if not docs:
                return False
            codigos = [x[0] for x in docs]
            qtd_impactos = db.session.query(EmpenhoImpactado.id).filter(
                EmpenhoImpactado.fase == fase,
                EmpenhoImpactado.codigo_documento.in_(codigos),
            ).count()
            if qtd_impactos == 0:
                return False

        return True

    def _limpar_fase_para_reprocessamento(self, inicio: date, fim: date, fase: int):
        """Limpa somente os dados da fase solicitada antes de um reprocessamento forçado.

        Isso é importante durante a homologação: versões anteriores podem ter
        deixado movimentos/impactos incorretos no banco. Reprocessar sem limpar
        faria o novo retorno da API ser somado aos registros antigos.
        """
        ug = str(self.portal.ug)
        gestao = str(self.portal.gestao)

        if fase == FASE_EMPENHO:
            # Os movimentos de histórico podem ter datas diferentes da data de
            # emissão do NE. Ainda assim, a descoberta dos empenhos respeita
            # estritamente o intervalo solicitado pelo usuário.
            db.session.query(EmpenhoMovimento).filter(
                EmpenhoMovimento.ug == ug,
                EmpenhoMovimento.gestao == gestao,
                EmpenhoMovimento.data_operacao >= inicio,
                EmpenhoMovimento.data_operacao <= fim,
            ).delete(synchronize_session=False)
            # Limpa apenas NEs futuros que versões anteriores possam ter gravado
            # fora do intervalo solicitado. Competências anteriores permanecem.
            db.session.query(Documento).filter(
                Documento.ug == ug, Documento.gestao == gestao,
                Documento.fase == FASE_EMPENHO, Documento.data_emissao > fim,
            ).delete(synchronize_session=False)

        elif fase in (FASE_LIQUIDACAO, FASE_PAGAMENTO):
            # Remove impactos e documentos somente da competência solicitada.
            # Assim as outras fases e competências permanecem intactas.
            codigos = [x[0] for x in db.session.query(Documento.codigo).filter(
                Documento.ug == ug, Documento.gestao == gestao,
                Documento.fase == fase,
                Documento.data_emissao >= inicio, Documento.data_emissao <= fim,
            ).all()]
            if codigos:
                db.session.query(EmpenhoImpactado).filter(
                    EmpenhoImpactado.fase == fase,
                    EmpenhoImpactado.codigo_documento.in_(codigos),
                ).delete(synchronize_session=False)
                db.session.query(Documento).filter(
                    Documento.ug == ug, Documento.gestao == gestao,
                    Documento.fase == fase,
                    Documento.data_emissao >= inicio, Documento.data_emissao <= fim,
                ).delete(synchronize_session=False)

        # Os marcadores de dia da fase também precisam ser removidos; caso
        # contrário o importador poderia considerar o dia já conferido e pular
        # a chamada à API.
        db.session.query(DiaImportado).filter(
            DiaImportado.ug == ug, DiaImportado.gestao == gestao,
            DiaImportado.fase == fase,
            DiaImportado.data >= inicio, DiaImportado.data <= fim,
        ).delete(synchronize_session=False)
        db.session.commit()

    def importar_incremental(self, inicio: date, fim: date, forcar=False, progress_callback=None, fase_somente=None):
        """Importa por dia/fase com retomada segura.

        Todas as fases respeitam estritamente o intervalo solicitado.
        Nenhuma chamada à listagem da API é feita para datas anteriores ao
        início ou posteriores ao fim informado pelo usuário.

        Um dia só é considerado concluído para fins de skip quando há
        evidência de documentos gravados no banco.
        """
        registro = Importacao(
            ug=str(self.portal.ug), gestao=str(self.portal.gestao),
            inicio=inicio, fim=fim, status="em_andamento"
        )
        db.session.add(registro)
        db.session.commit()

        resultado = {"1": {"documentos": 0, "impactos": 0}, "2": {"documentos": 0, "impactos": 0}, "3": {"documentos": 0, "impactos": 0}}
        # O intervalo informado pelo usuário é a única janela de processamento.
        # Não expandir até hoje: além de confundir a interface, isso fazia uma
        # reprocessamento de 10/03..10/03 continuar consultando 11/03, 12/03...
        # e assim por diante.
        dias_periodo = (fim - inicio).days + 1
        fases = (FASE_EMPENHO, FASE_LIQUIDACAO, FASE_PAGAMENTO) if fase_somente is None else (int(fase_somente),)
        total_etapas = max(1, dias_periodo * len(fases))
        etapas_concluidas = 0
        total_docs = 0
        total_impactos = 0
        self.portal.progress_callback = progress_callback

        # "forcar" agora significa reconstruir somente a(s) fase(s) que serão
        # executadas. Isso evita acumular registros de versões anteriores e
        # permite corrigir/testar uma fase sem reprocessar as demais.
        if forcar:
            for fase in fases:
                self._limpar_fase_para_reprocessamento(inicio, fim, fase)

        for fase in fases:
            atual = inicio
            limite = fim
            while atual <= limite:
                dia_registro = DiaImportado.query.filter_by(
                    ug=str(self.portal.ug), gestao=str(self.portal.gestao),
                    fase=fase, data=atual
                ).first()

                ja_processado = (not forcar) and self._dia_processado_com_dados(dia_registro, fase, atual)
                if ja_processado:
                    etapas_concluidas += 1
                    if progress_callback:
                        pct = min(99, int((etapas_concluidas / total_etapas) * 100))
                        progress_callback(
                            progresso=pct,
                            mensagem=f"Fase {fase} — já conferido {atual.strftime('%d/%m/%Y')}",
                            data_atual=atual.strftime('%d/%m/%Y'), fase=fase,
                            documentos=total_docs, impactos=total_impactos
                        )
                    atual += timedelta(days=1)
                    continue

                documentos_dia = 0
                impactos_dia = 0
                self.portal.progress_context = {
                    "progresso": min(99, int((etapas_concluidas / total_etapas) * 100)),
                    "data_atual": atual.strftime("%d/%m/%Y"),
                    "fase": fase,
                    "documentos": total_docs,
                    "impactos": total_impactos,
                }
                try:
                    if progress_callback:
                        progress_callback(
                            **self.portal.progress_context,
                            mensagem=f"Fase {fase} — consultando {atual.strftime('%d/%m/%Y')} no Portal"
                        )
                    for row in self.portal.iterar_documentos(atual, atual, fase):
                        documento = self.construir_documento(row, fase)
                        if documento is None:
                            continue

                        # Segurança adicional: mesmo que algum adaptador futuro
                        # retorne documento fora do intervalo, ele não será gravado.
                        if fase == FASE_EMPENHO and (
                            documento.data_emissao is None
                            or documento.data_emissao < inicio
                            or documento.data_emissao > fim
                        ):
                            continue

                        documento = self.salvar_documento(documento)
                        db.session.flush()
                        documentos_dia += 1
                        if progress_callback:
                            progress_callback(
                                progresso=min(99, int((etapas_concluidas / total_etapas) * 100)),
                                mensagem=f"Fase {fase} — {documentos_dia} documento(s) recebido(s) em {atual.strftime('%d/%m/%Y')}",
                                data_atual=atual.strftime('%d/%m/%Y'), fase=fase,
                                documentos=total_docs + documentos_dia,
                                impactos=total_impactos + impactos_dia,
                            )
                        if fase == FASE_EMPENHO:
                            impactos_dia += self.salvar_historico_empenho(documento)
                        elif fase in (FASE_LIQUIDACAO, FASE_PAGAMENTO):
                            impactos_dia += self.salvar_impactos(documento, fase)

                        # Commit em pequenos lotes: uma queda de conexão não
                        # desfaz todo o dia já processado. A chave idempotente
                        # dos movimentos/documentos impede duplicação no retry.
                        if documentos_dia and documentos_dia % 10 == 0:
                            db.session.commit()

                    resultado[str(fase)]["documentos"] += documentos_dia
                    resultado[str(fase)]["impactos"] += impactos_dia
                    total_docs += documentos_dia
                    total_impactos += impactos_dia

                    if dia_registro is None:
                        dia_registro = DiaImportado(
                            ug=str(self.portal.ug), gestao=str(self.portal.gestao),
                            fase=fase, data=atual
                        )
                        db.session.add(dia_registro)

                    dia_registro.documentos = documentos_dia
                    dia_registro.impactos = impactos_dia
                    dia_registro.verificado_em = datetime.utcnow()

                    registro.documentos += documentos_dia
                    registro.impactos += impactos_dia
                    setattr(registro, f"ultimo_dia_fase{fase}", atual)
                    registro.ultimo_dia_processado = atual
                    db.session.commit()
                except Exception:
                    db.session.rollback()
                    registro = Importacao.query.get(registro.id)
                    registro.status = "erro"
                    registro.erro = "Erro na fase %s em %s" % (fase, atual.strftime('%d/%m/%Y'))
                    db.session.commit()
                    raise

                etapas_concluidas += 1
                if progress_callback:
                    pct = min(99, int((etapas_concluidas / total_etapas) * 100))
                    situacao = f"{documentos_dia} documento(s)" if documentos_dia else "nenhum documento retornado; dia verificado"
                    progress_callback(
                        progresso=pct,
                        mensagem=f"Fase {fase} — {situacao} em {atual.strftime('%d/%m/%Y')}",
                        data_atual=atual.strftime('%d/%m/%Y'), fase=fase,
                        documentos=total_docs, impactos=total_impactos
                    )
                atual += timedelta(days=1)

        registro = Importacao.query.get(registro.id)
        registro.status = "concluida"
        registro.ultimo_dia_processado = fim
        db.session.commit()

        # Fechamento: confronta o detalhamento da API com o consolidado do Portal.
        # Quando houver divergência, o valor do Portal fica como valor final,
        # preservando os dois lados na tabela de conferência.
        try:
            consolidado = PortalConsolidadoService(self.portal.ug, self.portal.gestao)
            resultado["conferencia_portal"] = consolidado.conferir(inicio, fim)
        except Exception as exc:           
            # A falha da conferência não invalida os dados detalhados já importados.
            resultado["conferencia_portal"] = {"erro": str(exc)}
            registro.erro = f"Conferência Portal: {exc}"
            db.session.commit()

        if progress_callback:
            progress_callback(
                progresso=100, mensagem="Importação concluída",
                data_atual=fim.strftime('%d/%m/%Y'),
                documentos=total_docs, impactos=total_impactos
            )
        return resultado

    @staticmethod
    def _operacao_sinal(operacao):
        import unicodedata
        op = unicodedata.normalize("NFKD", str(operacao or "")).encode("ascii", "ignore").decode().upper().strip()
        if op in ("INCLUSAO", "EMISSAO", "REFORCO", "INCLUSAO/REFORCO") or "REFORCO" in op:
            return 1
        if any(t in op for t in ("ANUL", "CANCEL", "ESTORNO", "REDUCAO", "REDUCAO DE EMPENHO")):
            return -1
        return 0

    def salvar_movimentos_dados_abertos(self, portal, pacote, inicio=None, fim=None):
        """Persiste o histórico oficial de empenhos vindo dos Dados Abertos.

        A fonte é o arquivo ``Despesas_ItemEmpenhoHistorico.csv`` do Portal,
        não a planilha de validação e não a API. O histórico é idempotente por
        chave SHA-256 e pode ser reprocessado sem duplicar movimentos.
        """
        dados = portal.ler_empenhos_e_movimentos(pacote, inicio=None, fim=None)
        movimentos = dados["movimentos"]
        total_novos = 0
        total_lidos = len(movimentos)
        codigos_tocados = set()

        for mov in movimentos:
            codigo = str(mov["codigo"] or "").strip()
            if not codigo:
                continue
            # O arquivo de histórico pode trazer movimentos anteriores ao mês
            # do pacote. Mantemos todos: isso permite reconstruir o valor atual
            # de um NE e torna a importação incremental realmente cumulativa.
            material = json.dumps({
                "ug": str(self.portal.ug),
                "gestao": str(self.portal.gestao),
                "empenho": codigo,
                "data": mov["data"].isoformat(),
                "operacao": mov["operacao"],
                "valor": str(mov["valor"]),
                "raw": mov["raw"],
            }, ensure_ascii=False, sort_keys=True, default=str)
            chave = hashlib.sha256(material.encode("utf-8")).hexdigest()
            existente = EmpenhoMovimento.query.filter_by(chave=chave).first()
            if existente is None:
                existente = EmpenhoMovimento(
                    chave=chave,
                    ug=str(self.portal.ug),
                    gestao=str(self.portal.gestao),
                    empenho_codigo=codigo,
                    numero_documento=codigo,
                    data_operacao=mov["data"],
                    operacao=mov["operacao"],
                    valor=mov["valor"],
                    valor_api=mov["valor_api"],
                    valor_calculado=mov["valor_calculado"],
                    divergente=mov["divergente"],
                    valor_aproximado=mov["valor_aproximado"],
                    raw_json={"fonte": "Dados Abertos do Portal", "registro": mov["raw"]},
                )
                db.session.add(existente)
                total_novos += 1
            else:
                existente.valor = mov["valor"]
                existente.valor_api = mov["valor_api"]
                existente.valor_calculado = mov["valor_calculado"]
                existente.divergente = mov["divergente"]
                existente.valor_aproximado = mov["valor_aproximado"]
                existente.raw_json = {"fonte": "Dados Abertos do Portal", "registro": mov["raw"]}
            codigos_tocados.add(codigo)

        db.session.flush()

        # Atualiza o valor vigente de cada NE a partir do histórico oficial.
        # Para 2021+, o próprio Portal informa que as alterações do empenho
        # ficam registradas no histórico do item. O valor vigente é a soma
        # algébrica das operações de inclusão/reforço menos anulações/cancelamentos.
        docs = Documento.query.filter(
            Documento.ug == str(self.portal.ug),
            Documento.gestao == str(self.portal.gestao),
            Documento.fase == FASE_EMPENHO,
        ).all()
        atualizados = 0
        for doc in docs:
            codigo = str(doc.codigo)
            if codigos_tocados and codigo not in codigos_tocados:
                continue
            movimentos_doc = EmpenhoMovimento.query.filter_by(
                ug=str(self.portal.ug), gestao=str(self.portal.gestao), empenho_codigo=codigo
            ).all()
            if not movimentos_doc:
                continue
            total = Decimal("0")
            for m in movimentos_doc:
                sinal = self._operacao_sinal(m.operacao)
                if sinal:
                    total += Decimal(m.valor or 0) * sinal
            if total < 0 and abs(total) < Decimal("0.01"):
                total = Decimal("0")
            if total >= 0:
                doc.valor = total.quantize(Decimal("0.01"))
                atualizados += 1

        db.session.commit()
        return {
            "movimentos_lidos": total_lidos,
            "movimentos_novos": total_novos,
            "empenhos_atualizados": atualizados,
            "arquivo_historico": dados["arquivo_historico"],
            "arquivo_empenho": dados["arquivo_empenho"],
            "url": pacote.get("url"),
        }

    def importar_portal_aberto(self, inicio: date, fim: date, forcar=False, progress_callback=None):
        """Importação normal do ORÇA+: somente Dados Abertos oficiais do Portal.

        O pacote mensal consolidado é a fonte de fechamento. Não há chamadas à
        API, nem histórico/impactos via API durante esta rotina.
        """
        registro = Importacao(ug=str(self.portal.ug), gestao=str(self.portal.gestao), inicio=inicio, fim=fim, status="em_andamento")
        db.session.add(registro); db.session.commit()
        portal = PortalAbertoService(self.portal.ug, self.portal.gestao)
        meses=[]; cur=inicio.replace(day=1)
        while cur <= fim:
            meses.append(cur); cur=(cur.replace(day=28)+timedelta(days=4)).replace(day=1)
        total=max(1,len(meses)); resultado={"fonte":"Portal da Transparência - Dados Abertos", "modo":"portal_aberto", "meses":[]}
        if forcar:
            ExecucaoPortalMensal.query.filter_by(ug=str(self.portal.ug),gestao=str(self.portal.gestao)).filter(
                ExecucaoPortalMensal.mes.in_([m.strftime("%Y-%m") for m in meses])
            ).delete(synchronize_session=False)
            # Movimentos cuja competência está sendo reprocessada são removidos
            # para que o novo pacote oficial reconstrua exatamente esse período.
            db.session.query(EmpenhoMovimento).filter(
                EmpenhoMovimento.ug == str(self.portal.ug),
                EmpenhoMovimento.gestao == str(self.portal.gestao),
                EmpenhoMovimento.data_operacao >= inicio,
                EmpenhoMovimento.data_operacao <= fim,
            ).delete(synchronize_session=False)
            db.session.commit()
        try:
            for idx, mes_dt in enumerate(meses, 1):
                mes=mes_dt.strftime("%Y-%m")
                ja_importado = (not forcar) and ExecucaoPortalMensal.query.filter_by(ug=str(self.portal.ug),gestao=str(self.portal.gestao),mes=mes).first() is not None
                if ja_importado:
                    # Não refazemos o download do consolidado histórico. Para
                    # manter a atualização diária, porém, o último mês da
                    # janela sempre atualiza o histórico de empenhos, pois um NE
                    # pode receber reforço/anulação depois da primeira carga.
                    if mes_dt.year == fim.year and mes_dt.month == fim.month:
                        pacote_despesas = portal.importar_despesas_mes(mes_dt.year, mes_dt.month)
                        mov_info = self.salvar_movimentos_dados_abertos(portal, pacote_despesas, inicio=inicio, fim=fim)
                        if progress_callback: progress_callback(progresso=int(idx/total*100),mensagem=f"Portal — {mes} já importado; histórico de empenhos atualizado",data_atual=mes_dt.strftime("%d/%m/%Y"),fase="Portal",documentos=0,impactos=mov_info.get("movimentos_novos",0))
                    elif progress_callback:
                        progress_callback(progresso=int(idx/total*100),mensagem=f"Portal — {mes} já importado",data_atual=mes_dt.strftime("%d/%m/%Y"),fase="Portal",documentos=0,impactos=0)
                    continue
                pacote=portal.importar_mes(mes_dt.year,mes_dt.month)
                dados=portal.ler_execucao(pacote)
                # O pacote de execução mensal fornece o fechamento agregado.
                # O pacote "Despesas" do mesmo Portal fornece o histórico de
                # alterações dos NEs, necessário para que reforços/anulações
                # não sejam perdidos.
                pacote_despesas = portal.importar_despesas_mes(mes_dt.year, mes_dt.month)
                mov_info = self.salvar_movimentos_dados_abertos(portal, pacote_despesas, inicio=inicio, fim=fim)
                for old in ExecucaoPortalMensal.query.filter_by(ug=str(self.portal.ug),gestao=str(self.portal.gestao),mes=mes).all(): db.session.delete(old)
                for acao,v in dados["por_acao"].items():
                    db.session.add(ExecucaoPortalMensal(ug=str(self.portal.ug),gestao=str(self.portal.gestao),mes=mes,acao=acao,
                        empenhado=v["empenhado"],liquidado=v["liquidado"],pago=v["pago"],rp_pago=v["rp_pago"],
                        fonte_url=pacote["url"],arquivo=dados["arquivo"],importado_em=datetime.utcnow()))
                t=dados["totais"]
                conf=ConferenciaPortal.query.filter_by(ug=str(self.portal.ug),gestao=str(self.portal.gestao),mes=mes).first()
                if not conf: conf=ConferenciaPortal(ug=str(self.portal.ug),gestao=str(self.portal.gestao),mes=mes); db.session.add(conf)
                # Os nomes dos campos do consolidado diferem dos nomes das
                # colunas da tabela de importação para pago/RP. Nunca usar
                # `campo + "_portal"` diretamente para esses dois casos, pois
                # isso criaria atributos Python não persistidos no SQLAlchemy
                # (pago_2026_portal / rp_pago_portal).
                mapeamento = {
                    "empenhado": ("empenhado_portal", "empenhado_final", "origem_empenhado", "empenhado_api", t["empenhado"]),
                    "liquidado": ("liquidado_portal", "liquidado_final", "origem_liquidado", "liquidado_api", t["liquidado"]),
                    "pago_2026": ("pago_portal", "pago_final", "origem_pago", "pago_api", t["pago"]),
                    "rp_pago": ("rp_portal", "rp_final", "origem_rp", "rp_api", t["rp_pago"]),
                }
                for campo, (campo_portal, campo_final, campo_origem, campo_api, val) in mapeamento.items():
                    setattr(conf, campo_portal, val)
                    setattr(conf, campo_final, val)
                    setattr(conf, campo_origem, "PORTAL")
                    if getattr(conf, campo_api, None) is None:
                        setattr(conf, campo_api, Decimal("0"))
                conf.consultado_em=datetime.utcnow(); conf.fonte="Portal da Transparência"; conf.modo="dados_abertos"; conf.observacao=f"Arquivo oficial: {dados['arquivo']}"
                registro.ultimo_dia_processado=mes_dt
                registro.documentos += dados["rows"]
                db.session.commit()
                resultado["meses"].append({"mes":mes,"arquivo":dados["arquivo"],"linhas":dados["rows"],"url":pacote["url"],"tipo_pacote":pacote["tipo"],"movimentos":mov_info})
                if progress_callback: progress_callback(progresso=int(idx/total*100),mensagem=f"Portal — {mes} importado + histórico de empenhos",data_atual=mes_dt.strftime("%d/%m/%Y"),fase="Portal",documentos=registro.documentos,impactos=mov_info.get("movimentos_novos",0))
            registro.status="concluida"; registro.ultimo_dia_processado=fim; db.session.commit()
            if progress_callback: progress_callback(progresso=100,mensagem="Importação Portal concluída",data_atual=fim.strftime("%d/%m/%Y"),fase="Portal",documentos=registro.documentos,impactos=0)
            return resultado
        except Exception as exc:
            db.session.rollback(); registro=Importacao.query.get(registro.id); registro.status="erro"; registro.erro=str(exc); db.session.commit(); raise

    def importar(self, inicio: date, fim: date):
        # Compatibilidade com chamadas antigas.
        return self.importar_incremental(inicio, fim)

    def resumo(self, inicio=None, fim=None):
        """Retorna a execução mensal a partir da base importada do Portal.

        A tabela ``execucao_portal_mensal`` é a fonte oficial persistida pelo
        processo de importação dos Dados Abertos. O dashboard não deve
        recalcular o fechamento mensal a partir de Documento/EmpenhoMovimento
        nem substituir os valores por um snapshot antigo de conferência.

        O detalhamento por documentos continua disponível no endpoint
        ``/api/documentos``. Assim, o valor mensal exibido no dashboard é o
        mesmo valor que foi efetivamente importado do Portal; o clique pode
        ser usado para conferir a composição documental e eventuais
        divergências.
        """
        from app.models import ExecucaoPortalMensal, ConferenciaPortal

        inicio = inicio or date(2026, 1, 1)
        fim = fim or date(2026, 12, 31)

        # 1) Fonte principal: execução mensal persistida do Portal.
        # A mesma regra de escopo usada pelos endpoints do dashboard é
        # aplicada competência a competência: gestão selecionada primeiro;
        # UG como fallback apenas quando aquele mês não possui linhas na
        # gestão. Isso evita que o total mensal e os detalhes consultem
        # conjuntos diferentes de registros legados.
        meses = []
        cur = inicio.replace(day=1)
        while cur <= fim:
            meses.append(cur.strftime("%Y-%m"))
            cur = (cur.replace(day=28) + timedelta(days=4)).replace(day=1)
        rows = []
        ug = str(self.portal.ug)
        gestao = str(self.portal.gestao)

        def soma_significativa(candidatos):
            return sum(
                abs(Decimal(r.empenhado or 0)) + abs(Decimal(r.liquidado or 0)) +
                abs(Decimal(r.pago or 0)) + abs(Decimal(r.rp_pago or 0))
                for r in candidatos
            )

        for mes_ref in meses:
            todos = ExecucaoPortalMensal.query.filter_by(ug=ug, mes=mes_ref).all()
            exatos = [r for r in todos if str(r.gestao or '').strip() == gestao]
            if exatos and soma_significativa(exatos) > Decimal('0.00'):
                rows.extend(exatos)
                continue

            legados = [r for r in todos if not str(r.gestao or '').strip()]
            if legados and soma_significativa(legados) > Decimal('0.00'):
                rows.extend(legados)
                continue

            grupos = {}
            for r in todos:
                g = str(r.gestao or '').strip()
                if not g or g == gestao:
                    continue
                grupos.setdefault(g, []).append(r)
            candidatos = [(g, rs) for g, rs in grupos.items() if soma_significativa(rs) > Decimal('0.00')]
            if len(candidatos) == 1:
                rows.extend(candidatos[0][1])
            elif exatos:
                rows.extend(exatos)
            elif legados:
                rows.extend(legados)

        resumo = {}
        for r in rows:
            mes = str(r.mes)
            dados = resumo.setdefault(mes, {
                "Empenhado": 0.0,
                "Liquidado": 0.0,
                "Pago 2026": 0.0,
                "RP Pago": 0.0,
                "divergencias": 0,
            })
            dados["Empenhado"] += float(r.empenhado or 0)
            dados["Liquidado"] += float(r.liquidado or 0)
            dados["Pago 2026"] += float(r.pago or 0)
            dados["RP Pago"] += float(r.rp_pago or 0)

        # 1.1) Fallback de leitura para bases já importadas antes da criação
        # de execucao_portal_mensal. Não baixa nada do Portal e não grava
        # nada: recompõe a tabela a partir dos documentos que já estão no
        # MySQL. Isso evita exigir uma nova importação apenas para exibir o
        # fechamento mensal.
        #
        # Empenhado: usa o histórico de movimentos do NE, que é a mesma fonte
        # utilizada pelo detalhamento mensal da fase 1.
        # Liquidado/Pago/RP: usa os impactos já vinculados aos documentos das
        # fases 2 e 3, exatamente como o endpoint /api/documentos.
        if not rows:
            ug = str(self.portal.ug)
            gestao = str(self.portal.gestao)

            movimentos = EmpenhoMovimento.query.filter(
                EmpenhoMovimento.ug == ug,
                EmpenhoMovimento.gestao == gestao,
                EmpenhoMovimento.data_operacao >= inicio,
                EmpenhoMovimento.data_operacao <= fim,
            ).all()
            for mov in movimentos:
                op = str(mov.operacao or "").upper()
                if op in ("INCLUSAO", "REFORCO"):
                    sinal = 1.0
                elif any(t in op for t in ("ANUL", "CANCEL", "ESTORNO", "REDUCAO", "REDUÇÃO")):
                    sinal = -1.0
                else:
                    continue
                mes = mov.data_operacao.strftime("%Y-%m")
                dados = resumo.setdefault(mes, {
                    "Empenhado": 0.0, "Liquidado": 0.0,
                    "Pago 2026": 0.0, "RP Pago": 0.0,
                    "divergencias": 0,
                })
                dados["Empenhado"] += sinal * float(mov.valor or 0)

            docs_liq = Documento.query.filter(
                Documento.ug == ug, Documento.gestao == gestao,
                Documento.fase == FASE_LIQUIDACAO,
                Documento.data_emissao >= inicio, Documento.data_emissao <= fim,
            ).all()
            for doc in docs_liq:
                mes = doc.data_emissao.strftime("%Y-%m") if doc.data_emissao else None
                if not mes:
                    continue
                dados = resumo.setdefault(mes, {
                    "Empenhado": 0.0, "Liquidado": 0.0,
                    "Pago 2026": 0.0, "RP Pago": 0.0,
                    "divergencias": 0,
                })
                dados["Liquidado"] += sum(float(i.valor_liquidado or 0) for i in doc.impactos)

            docs_pag = Documento.query.filter(
                Documento.ug == ug, Documento.gestao == gestao,
                Documento.fase == FASE_PAGAMENTO,
                Documento.data_emissao >= inicio, Documento.data_emissao <= fim,
            ).all()
            for doc in docs_pag:
                mes = doc.data_emissao.strftime("%Y-%m") if doc.data_emissao else None
                if not mes:
                    continue
                dados = resumo.setdefault(mes, {
                    "Empenhado": 0.0, "Liquidado": 0.0,
                    "Pago 2026": 0.0, "RP Pago": 0.0,
                    "divergencias": 0,
                })
                dados["Pago 2026"] += sum(float(i.valor_pago or 0) for i in doc.impactos)
                dados["RP Pago"] += sum(float(i.valor_rp_pago or 0) for i in doc.impactos)

        # 2) Anexa informações de auditoria, sem substituir os valores
        # importados. ConferenciaPortal continua sendo histórico de comparação.
        fechamentos = ConferenciaPortal.query.filter_by(
            ug=str(self.portal.ug), gestao=str(self.portal.gestao)
        ).all()
        for f in fechamentos:
            if f.mes not in resumo:
                continue
            resumo[f.mes]["origem"] = {
                "Empenhado": f.origem_empenhado,
                "Liquidado": f.origem_liquidado,
                "Pago 2026": f.origem_pago,
                "RP Pago": f.origem_rp,
            }
            resumo[f.mes]["portal_divergente"] = any(
                x == "PORTAL" for x in (
                    f.origem_empenhado, f.origem_liquidado,
                    f.origem_pago, f.origem_rp
                )
            )

        # 3) Divergências de movimentos continuam sendo um indicador de
        # conferência documental, mas não alteram o fechamento do Portal.
        for mes, dados in resumo.items():
            try:
                ano, numero_mes = map(int, mes.split("-"))
                ini = date(ano, numero_mes, 1)
                fim_mes = date(ano, numero_mes, calendar.monthrange(ano, numero_mes)[1])
            except Exception:
                dados.setdefault("divergencias", 0)
                continue
            dados["divergencias"] = db.session.query(EmpenhoMovimento.id).filter(
                EmpenhoMovimento.ug == str(self.portal.ug),
                EmpenhoMovimento.gestao == str(self.portal.gestao),
                EmpenhoMovimento.data_operacao >= ini,
                EmpenhoMovimento.data_operacao <= fim_mes,
                EmpenhoMovimento.divergente.is_(True),
            ).count()

        return dict(sorted(resumo.items()))
