from sqlalchemy import func
from app import db
from app.models.documento import Documento

class DocumentoRepository:

    @staticmethod
    def por_periodo(inicio, fim, fase=None):
        query = Documento.query.filter(
            Documento.data_emissao >= inicio,
            Documento.data_emissao <= fim,
        )
        if fase is not None:
            query = query.filter(Documento.fase == fase)
        return query.all()

    @staticmethod
    def contar_por_fase():
        rows = (
            db.session.query(Documento.fase, func.count(Documento.codigo))
            .group_by(Documento.fase)
            .all()
        )
        return {fase: total for fase, total in rows}
