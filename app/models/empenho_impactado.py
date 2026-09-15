import hashlib
import json
from app import db

class EmpenhoImpactado(db.Model):
    __tablename__ = "empenhos_impactados"

    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)

    # Chave estável da linha real retornada pela API. Não usar apenas
    # documento+fase+empenho, pois um mesmo empenho pode aparecer em vários
    # itens/subitens de um mesmo documento.
    chave = db.Column(db.String(64), nullable=False, unique=True)

    codigo_documento = db.Column(db.String(150), nullable=False)
    fase = db.Column(db.Integer, nullable=False)
    empenho_codigo = db.Column(db.String(150), nullable=False, index=True)

    valor = db.Column(db.Numeric(18, 2), nullable=False, default=0)
    valor_liquidado = db.Column(db.Numeric(18, 2), nullable=False, default=0)
    valor_pago = db.Column(db.Numeric(18, 2), nullable=False, default=0)
    valor_rp_pago = db.Column(db.Numeric(18, 2), nullable=False, default=0)

    raw_json = db.Column(db.JSON, nullable=True)
