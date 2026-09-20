from decimal import Decimal
from datetime import datetime
from app import db

class Orcamento(db.Model):
    __tablename__ = "orcamentos"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    ug = db.Column(db.String(30), nullable=False, index=True)
    gestao = db.Column(db.String(30), nullable=True)
    categoria = db.Column(db.String(400), nullable=False, default="", index=True)
    ano = db.Column(db.Integer, nullable=False, index=True)
    valor = db.Column(db.Numeric(18, 2), nullable=False, default=Decimal("0.00"))
    saldo_rp_inicial = db.Column(db.Numeric(18, 2), nullable=True)

    # Campos legados mantidos para compatibilidade com instalações anteriores.
    dotacao_inicial = db.Column(db.Numeric(18, 2), nullable=True)
    dotacao_atualizada = db.Column(db.Numeric(18, 2), nullable=True)
    observacao = db.Column(db.Text, nullable=True)
    criado_em = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    atualizado_em = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    __table_args__ = (
        db.UniqueConstraint("ug", "gestao", "ano", "categoria", name="uq_orcamento_ug_gestao_ano_categoria"),
    )
