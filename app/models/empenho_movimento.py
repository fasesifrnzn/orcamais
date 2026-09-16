from datetime import date, datetime
from decimal import Decimal
from app import db

class EmpenhoMovimento(db.Model):
    __tablename__ = "empenhos_movimentos"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    chave = db.Column(db.String(64), nullable=False, unique=True, index=True)
    ug = db.Column(db.String(30), nullable=False, index=True)
    gestao = db.Column(db.String(30), nullable=False, index=True)
    empenho_codigo = db.Column(db.String(150), nullable=False, index=True)
    numero_documento = db.Column(db.String(100), nullable=False, index=True)
    data_operacao = db.Column(db.Date, nullable=False, index=True)
    operacao = db.Column(db.String(50), nullable=False, index=True)
    valor = db.Column(db.Numeric(18, 2), nullable=False, default=Decimal("0.00"))
    valor_api = db.Column(db.Numeric(18, 2), nullable=True)
    valor_calculado = db.Column(db.Numeric(18, 4), nullable=True)
    divergente = db.Column(db.Boolean, nullable=False, default=False, index=True)
    valor_aproximado = db.Column(db.Boolean, nullable=False, default=False)
    raw_json = db.Column(db.JSON, nullable=True)
    criado_em = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
