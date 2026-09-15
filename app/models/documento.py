from decimal import Decimal
from app import db

class Documento(db.Model):
    __tablename__ = "documentos"

    codigo = db.Column(db.String(150), primary_key=True)
    fase = db.Column(db.Integer, primary_key=True)

    data_emissao = db.Column(db.Date, nullable=True, index=True)
    ug = db.Column(db.String(30), nullable=True, index=True)
    gestao = db.Column(db.String(30), nullable=True)
    numero_documento = db.Column(db.String(100), nullable=True)

    favorecido = db.Column(db.String(100), nullable=True)
    favorecido_nome = db.Column(db.String(500), nullable=True)

    descricao = db.Column(db.Text, nullable=True)

    grupo_despesa = db.Column(db.String(200), nullable=True)
    elemento_despesa = db.Column(db.String(200), nullable=True)
    modalidade_aplicacao = db.Column(db.String(300), nullable=True)
    plano_orcamentario = db.Column(db.String(400), nullable=True)
    acao = db.Column(db.String(400), nullable=True)
    funcao = db.Column(db.String(200), nullable=True)
    subfuncao = db.Column(db.String(200), nullable=True)

    # Campos gerenciais adicionados na evolução 0.5.x.
    tipo_despesa = db.Column(db.String(120), nullable=True)
    natureza_despesa = db.Column(db.String(300), nullable=True)
    contrato = db.Column(db.String(150), nullable=True)
    tipo_fornecedor = db.Column(db.String(80), nullable=True)
    processo = db.Column(db.String(200), nullable=True)
    categoria_gerencial = db.Column(db.String(80), nullable=True)

    valor = db.Column(db.Numeric(18, 2), nullable=False, default=Decimal("0.00"))

    # Para pagamentos, preenchido após o cruzamento com o empenho.
    origem_pagamento = db.Column(db.String(30), nullable=True)

    raw_json = db.Column(db.JSON, nullable=True)

    impactos = db.relationship(
        "EmpenhoImpactado",
        primaryjoin=(
            "and_(Documento.codigo == foreign(EmpenhoImpactado.codigo_documento), "
            "Documento.fase == foreign(EmpenhoImpactado.fase))"
        ),
        cascade="all, delete-orphan",
        lazy="selectin",
    )
