from datetime import datetime
from app import db

class Importacao(db.Model):
    __tablename__ = "importacoes"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    ug = db.Column(db.String(30), nullable=False, index=True)
    gestao = db.Column(db.String(30), nullable=True)
    inicio = db.Column(db.Date, nullable=False)
    fim = db.Column(db.Date, nullable=False)
    ultimo_dia_processado = db.Column(db.Date, nullable=True)
    ultimo_dia_fase1 = db.Column(db.Date, nullable=True)
    ultimo_dia_fase2 = db.Column(db.Date, nullable=True)
    ultimo_dia_fase3 = db.Column(db.Date, nullable=True)
    status = db.Column(db.String(30), nullable=False, default="concluida")
    documentos = db.Column(db.Integer, nullable=False, default=0)
    impactos = db.Column(db.Integer, nullable=False, default=0)
    erro = db.Column(db.Text, nullable=True)
    criado_em = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    atualizado_em = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
