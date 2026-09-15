from app import db

class EmpenhoImpactado(db.Model):
    __tablename__ = "empenhos_impactados"

    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)

    codigo_documento = db.Column(db.String(150), nullable=False)
    fase = db.Column(db.Integer, nullable=False)

    empenho_codigo = db.Column(db.String(150), nullable=False, index=True)
    # Valores específicos retornados pela API para cada fase.
    # `valor` permanece como compatibilidade e representa o valor principal da fase.
    valor = db.Column(db.Numeric(18, 2), nullable=False, default=0)
    valor_liquidado = db.Column(db.Numeric(18, 2), nullable=False, default=0)
    valor_pago = db.Column(db.Numeric(18, 2), nullable=False, default=0)
    valor_rp_pago = db.Column(db.Numeric(18, 2), nullable=False, default=0)

    raw_json = db.Column(db.JSON, nullable=True)

    __table_args__ = (
        db.UniqueConstraint(
            "codigo_documento",
            "fase",
            "empenho_codigo",
            name="uq_documento_fase_empenho",
        ),
    )
