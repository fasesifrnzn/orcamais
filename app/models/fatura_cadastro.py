from datetime import datetime
from decimal import Decimal
from app import db

class FaturaCadastro(db.Model):
    """Lançamento de fatura/processo; o código do contrato vive em categorias."""
    __tablename__ = "faturas"
    id = db.Column(db.Integer, primary_key=True)
    ug = db.Column(db.String(30), nullable=False, index=True)
    gestao = db.Column(db.String(30), nullable=False, index=True)
    processo = db.Column(db.String(200), nullable=False, default="")
    categoria_id = db.Column(db.Integer, db.ForeignKey("categorias.id", ondelete="RESTRICT"), nullable=True, index=True)
    empenho_codigo = db.Column(db.String(150), nullable=True, index=True)
    categoria = db.relationship("Categoria", lazy="joined")
    fornecedor = db.Column(db.String(500), nullable=False, default="")
    descricao = db.Column(db.Text, nullable=True)
    mes = db.Column(db.Integer, nullable=False)
    ano = db.Column(db.Integer, nullable=False)
    valor = db.Column(db.Numeric(18,2), nullable=False, default=Decimal("0.00"))
    pagamentos = db.Column(db.JSON, nullable=False, default=list)
    # Códigos de documentos associados pela rotina automática de conciliação.
    pagamentos_automaticos = db.Column(db.JSON, nullable=False, default=list)
    data_pagamento_siafi = db.Column(db.Date, nullable=True)
    suap_autorizado_em = db.Column(db.DateTime, nullable=True)
    suap_autorizado_por = db.Column(db.String(200), nullable=True)
    siafi_documento_pagamento = db.Column(db.String(100), nullable=True)
    siafi_pago_em = db.Column(db.DateTime, nullable=True)
    # Baixa manual independente de documento vinculado do SIAFI.
    pagamento_manual = db.Column(db.Boolean, nullable=False, default=False)
    pagamento_manual_em = db.Column(db.DateTime, nullable=True)
    pagamento_manual_por = db.Column(db.String(200), nullable=True)
    origem = db.Column(db.String(30), nullable=False, default="manual")
    chave_importacao = db.Column(db.String(64), nullable=True, unique=True)
    criado_em = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    atualizado_em = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    @property
    def contrato(self):
        return self.categoria.codigo if self.categoria else ""

    @property
    def cor_contrato(self):
        return self.categoria.cor if self.categoria else ""
