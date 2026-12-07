from app import db

class ContratoGerencial(db.Model):
    __tablename__ = 'contratos_gerenciais'
    id = db.Column(db.Integer, primary_key=True)
    ug = db.Column(db.String(30), nullable=False, default='')
    gestao = db.Column(db.String(30), nullable=False, default='')
    codigo = db.Column(db.String(100), nullable=False)
    descricao = db.Column(db.String(255), nullable=True)
    cor = db.Column(db.String(7), nullable=True, default='#e4eee8')
    __table_args__ = (db.UniqueConstraint('ug', 'gestao', 'codigo', name='uq_contrato_gerencial_campus_codigo'),)

class VinculoFornecedorContrato(db.Model):
    __tablename__ = 'vinculos_fornecedor_contrato'
    id = db.Column(db.Integer, primary_key=True)
    ug = db.Column(db.String(30), nullable=False, default='')
    gestao = db.Column(db.String(30), nullable=False, default='')
    fornecedor_codigo = db.Column(db.String(100), nullable=False)
    fornecedor_nome = db.Column(db.String(500), nullable=True)
    contrato_id = db.Column(db.Integer, db.ForeignKey('contratos_gerenciais.id', ondelete='CASCADE'), nullable=False)
    contrato = db.relationship('ContratoGerencial', lazy='joined')
    __table_args__ = (db.UniqueConstraint('ug', 'gestao', 'fornecedor_codigo', 'contrato_id', name='uq_vinculo_fornecedor_contrato'),)
