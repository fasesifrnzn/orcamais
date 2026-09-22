from decimal import Decimal
from app import db

class ExecucaoPortalMensal(db.Model):
    __tablename__ = "execucao_portal_mensal"
    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    ug = db.Column(db.String(30), nullable=False, index=True)
    gestao = db.Column(db.String(30), nullable=True, index=True)
    mes = db.Column(db.String(7), nullable=False, index=True)
    acao = db.Column(db.String(500), nullable=False)
    empenhado = db.Column(db.Numeric(18,2), nullable=False, default=Decimal("0"))
    liquidado = db.Column(db.Numeric(18,2), nullable=False, default=Decimal("0"))
    pago = db.Column(db.Numeric(18,2), nullable=False, default=Decimal("0"))
    rp_pago = db.Column(db.Numeric(18,2), nullable=False, default=Decimal("0"))
    fonte_url = db.Column(db.String(500), nullable=True)
    arquivo = db.Column(db.String(300), nullable=True)
    importado_em = db.Column(db.DateTime, nullable=False)
    __table_args__ = (db.UniqueConstraint("ug","gestao","mes","acao",name="uq_execucao_portal_mes_acao"),)
