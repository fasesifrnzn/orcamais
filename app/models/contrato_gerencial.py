from app import db

class Categoria(db.Model):
    """Categoria/contrato gerencial: cadastro único do código do contrato."""
    __tablename__ = 'categorias'
    id = db.Column(db.Integer, primary_key=True)
    ug = db.Column(db.String(30), nullable=False, default='')
    gestao = db.Column(db.String(30), nullable=False, default='')
    codigo = db.Column(db.String(100), nullable=False)
    descricao = db.Column(db.String(255), nullable=True)  # legado, mantido para compatibilidade
    numero_contrato = db.Column(db.String(100), nullable=True)
    tipo_contrato = db.Column(db.String(50), nullable=True)
    natureza_despesa = db.Column(db.String(300), nullable=True)  # legado, mantido sem uso no gráfico
    acao_orcamentaria = db.Column(db.String(400), nullable=True)
    cor = db.Column(db.String(7), nullable=True, default='#e4eee8')
    mes_renovacao = db.Column(db.Integer, nullable=True)
    reajuste_percentual = db.Column(db.Numeric(7, 3), nullable=False, default=5.0)
    __table_args__ = (db.UniqueConstraint('ug', 'gestao', 'codigo', name='uq_categoria_ug_gestao_codigo'),)

# Compatibilidade com os módulos já existentes de configuração de contratos.
ContratoGerencial = Categoria

class VinculoFornecedorContrato(db.Model):
    __tablename__ = 'vinculos_fornecedor_contrato'
    id = db.Column(db.Integer, primary_key=True)
    ug = db.Column(db.String(30), nullable=False, default='')
    gestao = db.Column(db.String(30), nullable=False, default='')
    fornecedor_codigo = db.Column(db.String(100), nullable=False)
    fornecedor_nome = db.Column(db.String(500), nullable=True)
    contrato_id = db.Column(db.Integer, db.ForeignKey('categorias.id', ondelete='CASCADE'), nullable=False)
    contrato = db.relationship('Categoria', lazy='joined')
    __table_args__ = (db.UniqueConstraint('ug', 'gestao', 'fornecedor_codigo', 'contrato_id', name='uq_vinculo_fornecedor_contrato'),)


class ContratoEmpenho(db.Model):
    """Empenhos explicitamente associados a um contrato gerencial."""
    __tablename__ = 'vinculos_empenho_contrato'
    id = db.Column(db.Integer, primary_key=True)
    ug = db.Column(db.String(30), nullable=False, default='')
    gestao = db.Column(db.String(30), nullable=False, default='')
    contrato_id = db.Column(db.Integer, db.ForeignKey('categorias.id', ondelete='CASCADE'), nullable=False, index=True)
    empenho_codigo = db.Column(db.String(150), nullable=False, index=True)
    fornecedor_codigo = db.Column(db.String(100), nullable=True)
    __table_args__ = (db.UniqueConstraint('ug', 'gestao', 'empenho_codigo', name='uq_empenho_vinculado_unico'),)


class ContratoValorReferencia(db.Model):
    """Valor de referência anual e critério usado para obtê-lo."""
    __tablename__ = 'contratos_valores_referencia'
    id = db.Column(db.Integer, primary_key=True)
    ug = db.Column(db.String(30), nullable=False, default='')
    gestao = db.Column(db.String(30), nullable=False, default='')
    contrato_id = db.Column(db.Integer, db.ForeignKey('categorias.id', ondelete='CASCADE'), nullable=False, index=True)
    exercicio = db.Column(db.Integer, nullable=False)
    criterio = db.Column(db.String(30), nullable=False)  # media_12_meses, media_exercicio, fixo
    valor = db.Column(db.Numeric(18, 2), nullable=False)
    meses_considerados = db.Column(db.Integer, nullable=True)
    atualizado_em = db.Column(db.DateTime, nullable=False, server_default=db.func.current_timestamp(), onupdate=db.func.current_timestamp())
    __table_args__ = (db.UniqueConstraint('contrato_id', 'exercicio', name='uq_contrato_valor_exercicio'),)


class TipoContrato(db.Model):
    """Catálogo de tipos de contrato configurável por campus/gestão."""
    __tablename__ = 'tipos_contrato'
    id = db.Column(db.Integer, primary_key=True)
    ug = db.Column(db.String(30), nullable=False, default='')
    gestao = db.Column(db.String(30), nullable=False, default='')
    nome = db.Column(db.String(80), nullable=False)
    ordem = db.Column(db.Integer, nullable=False, default=0)
    criado_em = db.Column(db.DateTime, nullable=False, server_default=db.func.current_timestamp())
    __table_args__ = (db.UniqueConstraint('ug', 'gestao', 'nome', name='uq_tipo_contrato_campus_nome'),)


class ContratoExercicio(db.Model):
    """Disponibilidade de um contrato em determinado exercício; ausência de linha = ativo por compatibilidade."""
    __tablename__ = 'contratos_exercicios'
    id = db.Column(db.Integer, primary_key=True)
    contrato_id = db.Column(db.Integer, db.ForeignKey('categorias.id', ondelete='CASCADE'), nullable=False, index=True)
    exercicio = db.Column(db.Integer, nullable=False)
    ativo = db.Column(db.Boolean, nullable=False, default=True)
    atualizado_em = db.Column(db.DateTime, nullable=False, server_default=db.func.current_timestamp(), onupdate=db.func.current_timestamp())
    __table_args__ = (db.UniqueConstraint('contrato_id', 'exercicio', name='uq_contrato_exercicio'),)
