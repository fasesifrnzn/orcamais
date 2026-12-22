import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from app import db
from app.models import DiaImportado
from app.services.execucao_service import ExecucaoService
from app.services.portal_data_atualizacao_service import consultar_data_portal

_scheduler=None

def iniciar_scheduler(app, unidades):
    global _scheduler
    if os.getenv("AUTO_SYNC_ENABLED", "1").lower() not in ("1", "true", "sim", "yes") or _scheduler:
        return
    tz=ZoneInfo(os.getenv("ORCA_TIMEZONE", "America/Fortaleza"))
    _scheduler=BackgroundScheduler(timezone=tz)
    def rotina():
        with app.app_context():
            pares=db.session.query(DiaImportado.ug, DiaImportado.gestao).distinct().all()
            # Include configured units if they have not produced an import record yet.
            for u in (unidades or []):
                if isinstance(u, dict):
                    ug=str(u.get("ug") or u.get("codigo_ug") or ""); gestao=str(u.get("gestao") or "")
                    if ug and (ug,gestao) not in pares: pares.append((ug,gestao))
            for ug, gestao in pares:
                try:
                    # Portal page publishes its own last-updated date in HTML.
                    status=consultar_data_portal(ug=ug)
                    data_portal=datetime.strptime(status["data_atualizacao_portal"], "%Y-%m-%d").date()
                    # Reprocessa uma janela móvel para corrigir lacunas: o marcador
                    # DiaImportado pode avançar mesmo quando a consulta retornou zero
                    # documentos, impedindo que dias anteriores sejam tentados novamente.
                    hoje=datetime.now(tz).date()
                    limite=min(data_portal, hoje)
                    janela_dias=max(30, int(os.getenv("AUTO_SYNC_LOOKBACK_DAYS", "45")))
                    inicio=max(datetime(2020,1,1).date(), limite-timedelta(days=janela_dias-1))
                    if inicio <= limite:
                        # Força a consulta dos dias da janela para não confiar em
                        # marcadores de importação sem documentos. Não apaga dados
                        # fora da janela nem ultrapassa a data oficial do Portal.
                        ExecucaoService(ug,gestao).importar_incremental(inicio, limite, forcar=True)
                    # Após a importação, concilia automaticamente todas as faturas
                    # com pagamentos que contenham o número exato do processo.
                    from app.services.vinculacao_faturas_service import atualizar_vinculacoes
                    atualizar_vinculacoes(ug, gestao, ano=None)
                    # Atualiza a data de referência somente após tentativa de importação.
                    consultar_data_portal(ug=ug)
                except Exception as exc:
                    app.logger.exception("Falha na atualização diária UG %s: %s", ug, exc)
                    db.session.rollback()
    # Morning run in the configured local timezone.
    _scheduler.add_job(rotina, CronTrigger(hour=int(os.getenv("AUTO_SYNC_HOUR", "3")), minute=0, timezone=tz), id="atualizacao-diaria", replace_existing=True, coalesce=True, max_instances=1)
    _scheduler.start()
