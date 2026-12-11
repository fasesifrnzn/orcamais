import os
from datetime import timedelta
from flask import Flask, request, session, redirect, url_for, jsonify
from dotenv import load_dotenv
from flask_sqlalchemy import SQLAlchemy

load_dotenv()

db = SQLAlchemy()

def create_app():
    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "troque-esta-chave")
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = os.getenv("SESSION_COOKIE_SECURE", "1").lower() in ("1", "true", "sim", "yes")
    app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=8)
    app.config["SQLALCHEMY_DATABASE_URI"] = os.getenv("DATABASE_URL")
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

    if not app.config["SQLALCHEMY_DATABASE_URI"]:
        raise RuntimeError("DATABASE_URL não configurada.")

    db.init_app(app)

    from app.controllers.dashboard_controller import dashboard_bp
    from app.controllers.importacao_controller import importacao_bp

    app.register_blueprint(dashboard_bp)
    app.register_blueprint(importacao_bp)

    @app.before_request
    def exigir_login_suap():
        caminho = request.path or "/"
        liberados = ("/login", "/logout", "/api/session", "/api/suap/status", "/api/suap/client-login", "/static/", "/favicon.ico", "/health")
        if any(caminho == x or caminho.startswith(x) for x in liberados):
            return None
        if session.get("authenticated"):
            return None
        if caminho.startswith("/api/"):
            return jsonify({"erro": "Sessão expirada. Entre novamente com o SUAP."}), 401
        return redirect(url_for("dashboard.login", next=caminho))

    @app.context_processor
    def contexto_usuario():
        return {"usuario_logado": session.get("suap_user") if session.get("authenticated") else None}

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
