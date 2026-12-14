"""Reset semua akun ke password 'password123' dan membuka akun yang terkunci.
Memakai pengaturan database dari .env (SQLite atau MySQL)."""
from werkzeug.security import generate_password_hash
from app import create_app
from app.database import execute_db, query_db

app = create_app()
with app.app_context():
    execute_db(
        "UPDATE users SET password_hash = ?, failed_login_attempts = 0, account_status = 'ACTIVE'",
        (generate_password_hash('password123'),),
    )
    total = query_db("SELECT COUNT(*) AS total FROM users", one=True)['total']
    print(f"Password {total} akun direset ke: password123 ({app.config['DB_TYPE']})")
