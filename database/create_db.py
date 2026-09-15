from app import create_app, db

app = create_app()

with app.app_context():
    db.create_all()
    print("Banco/tabelas criados ou atualizados a partir dos modelos ORM.")
