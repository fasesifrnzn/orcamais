from datetime import datetime
from app import db

class ApiAuditoria(db.Model):
    __tablename__ = "api_auditorias"

    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    ug = db.Column(db.String(30), nullable=True, index=True)
    gestao = db.Column(db.String(30), nullable=True, index=True)
    metodo = db.Column(db.String(10), nullable=False)
    endpoint = db.Column(db.String(255), nullable=False, index=True)
    parametros_json = db.Column(db.JSON, nullable=True)
    http_status = db.Column(db.Integer, nullable=True, index=True)
    tentativa = db.Column(db.Integer, nullable=False, default=1)
    duracao_ms = db.Column(db.Integer, nullable=True)
    sucesso = db.Column(db.Boolean, nullable=False, default=False, index=True)
    resposta_json = db.Column(db.JSON, nullable=True)
    resposta_texto = db.Column(db.Text, nullable=True)
    erro = db.Column(db.Text, nullable=True)
    consultado_em = db.Column(db.DateTime, default=datetime.utcnow, nullable=False, index=True)
