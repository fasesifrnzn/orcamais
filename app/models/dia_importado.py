from datetime import datetime
from app import db

class DiaImportado(db.Model):
    __tablename__ = "dias_importados"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    ug = db.Column(db.String(30), nullable=False, index=True)
    gestao = db.Column(db.String(30), nullable=True, index=True)
    fase = db.Column(db.Integer, nullable=False, index=True)
    data = db.Column(db.Date, nullable=False, index=True)
    documentos = db.Column(db.Integer, nullable=False, default=0)
    impactos = db.Column(db.Integer, nullable=False, default=0)
    verificado_em = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    criado_em = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (
        db.UniqueConstraint("ug", "gestao", "fase", "data", name="uq_dia_importado"),
    )
