from datetime import datetime
from decimal import Decimal
from app import db

class ConferenciaPortal(db.Model):
    __tablename__ = "conferencias_portal"

    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    ug = db.Column(db.String(30), nullable=False, index=True)
    gestao = db.Column(db.String(30), nullable=True, index=True)
    mes = db.Column(db.String(7), nullable=False, index=True)

    empenhado_api = db.Column(db.Numeric(18, 2), nullable=False, default=Decimal("0.00"))
    liquidado_api = db.Column(db.Numeric(18, 2), nullable=False, default=Decimal("0.00"))
    pago_api = db.Column(db.Numeric(18, 2), nullable=False, default=Decimal("0.00"))
    rp_api = db.Column(db.Numeric(18, 2), nullable=False, default=Decimal("0.00"))

    empenhado_portal = db.Column(db.Numeric(18, 2), nullable=False, default=Decimal("0.00"))
    liquidado_portal = db.Column(db.Numeric(18, 2), nullable=False, default=Decimal("0.00"))
    pago_portal = db.Column(db.Numeric(18, 2), nullable=False, default=Decimal("0.00"))
    rp_portal = db.Column(db.Numeric(18, 2), nullable=False, default=Decimal("0.00"))

    empenhado_final = db.Column(db.Numeric(18, 2), nullable=False, default=Decimal("0.00"))
    liquidado_final = db.Column(db.Numeric(18, 2), nullable=False, default=Decimal("0.00"))
    pago_final = db.Column(db.Numeric(18, 2), nullable=False, default=Decimal("0.00"))
    rp_final = db.Column(db.Numeric(18, 2), nullable=False, default=Decimal("0.00"))

    origem_empenhado = db.Column(db.String(20), nullable=False, default="API")
    origem_liquidado = db.Column(db.String(20), nullable=False, default="API")
    origem_pago = db.Column(db.String(20), nullable=False, default="API")
    origem_rp = db.Column(db.String(20), nullable=False, default="API")

    consultado_em = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    fonte = db.Column(db.String(100), nullable=False, default="Portal da Transparência")
    modo = db.Column(db.String(30), nullable=False, default="snapshot_homologacao")
    observacao = db.Column(db.Text, nullable=True)
    status_verificacao = db.Column(db.String(20), nullable=False, default="PENDENTE")
    verificado_em = db.Column(db.DateTime, nullable=True)
    observacao_verificacao = db.Column(db.Text, nullable=True)

    __table_args__ = (
        db.UniqueConstraint("ug", "gestao", "mes", name="uq_conferencia_portal_ug_gestao_mes"),
    )
