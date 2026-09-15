import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from app import db
from app.models import DiaImportado
from app.services.execucao_service import ExecucaoService

_scheduler=None

def iniciar_scheduler(app, unidades):
    global _scheduler
    if os.getenv("AUTO_SYNC_ENABLED","1").lower() not in ("1","true","sim","yes") or _scheduler:return
    tz=ZoneInfo(os.getenv("ORCA_TIMEZONE","America/Fortaleza"));_scheduler=BackgroundScheduler(timezone=tz)
    def rotina():
        ontem=datetime.now(tz).date()-timedelta(days=1)
        with app.app_context():
            # Atualiza somente campi que já tiveram alguma importação. Cada UG
            # é processada separadamente, evitando uma consulta consolidada de 25 campi.
            pares=db.session.query(DiaImportado.ug,DiaImportado.gestao).distinct().all()
            for ug,gestao in pares:
                try: ExecucaoService(ug,gestao).importar_incremental(ontem,ontem)
                except Exception as exc: app.logger.exception("Falha na atualização automática UG %s: %s",ug,exc)
    _scheduler.add_job(rotina,CronTrigger(hour=0,minute=1,timezone=tz),id="atualizacao-diaria",replace_existing=True,coalesce=True,max_instances=1)
    _scheduler.start()
