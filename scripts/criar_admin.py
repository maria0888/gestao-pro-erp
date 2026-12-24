"""Cria o primeiro usuário administrador e mostra a chave de API (uma única vez).

Uso: python scripts/criar_admin.py "Nome do Admin"
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import db, security  # noqa: E402

conn = db.connect()
db.init(conn)
nome = sys.argv[1] if len(sys.argv) > 1 else "Administrador"
print("Chave de API (guarde em local seguro):", security.create_user(conn, nome, "admin"))
