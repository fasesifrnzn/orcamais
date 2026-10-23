from datetime import datetime
from app import db

class AlteracaoRubrica(db.Model):
    __tablename__ = "alteracoes_rubrica"
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    ug = db.Column(db.String(30), nullable=False, index=True)
    gestao = db.Column(db.String(30), nullable=True)
    ano = db.Column(db.Integer, nullable=False, index=True)
    rubrica_origem = db.Column(db.String(400), nullable=False)
    rubrica_destino = db.Column(db.String(400), nullable=False)
    valor = db.Column(db.Numeric(18, 2), nullable=False)
    tipo = db.Column(db.String(30), nullable=False, default="transferencia")
    justificativa = db.Column(db.Text, nullable=True)
    criado_em = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
