import os
from flask import Flask
from dotenv import load_dotenv
from flask_sqlalchemy import SQLAlchemy

load_dotenv()

db = SQLAlchemy()

def create_app():
    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "dev")
    app.config["SQLALCHEMY_DATABASE_URI"] = os.getenv("DATABASE_URL")
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

    if not app.config["SQLALCHEMY_DATABASE_URI"]:
        raise RuntimeError("DATABASE_URL não configurada.")

    db.init_app(app)

    from app.controllers.dashboard_controller import dashboard_bp
    from app.controllers.importacao_controller import importacao_bp

    app.register_blueprint(dashboard_bp)
    app.register_blueprint(importacao_bp)

    with app.app_context():
        from app.models import Documento, EmpenhoImpactado, Importacao, DiaImportado, Orcamento, EmpenhoMovimento, ConferenciaPortal, ExecucaoPortalMensal, ContratoGerencial, VinculoFornecedorContrato, FaturaCadastro
        from database.schema import ensure_schema
        ensure_schema()

    if os.getenv("AUTO_SYNC_ENABLED", "1").lower() in ("1", "true", "sim", "yes"):
        if not app.debug or os.environ.get("WERKZEUG_RUN_MAIN") == "true":
            from app.services.scheduler_service import iniciar_scheduler
            import json
            with open("config/unidades_gestoras.json", encoding="utf-8") as f: unidades=json.load(f)
            iniciar_scheduler(app, unidades)

    return app
