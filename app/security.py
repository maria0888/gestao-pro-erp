"""Autenticação por chave de API com papéis (admin e operador) e trilha de auditoria.

As chaves nunca são guardadas: só o hash SHA-256. A chave aparece uma única vez, na criação.
"""
import hashlib
import hmac
import json
import secrets
import sqlite3

PERMISSIONS = {
    "admin": {"produtos:escrever", "estoque:mover", "vendas:criar", "vendas:cancelar", "notas:emitir",
              "clientes:escrever", "agenda:escrever", "usuarios:gerir", "auditoria:ler", "ler"},
    "operador": {"estoque:mover", "vendas:criar", "notas:emitir", "clientes:escrever", "agenda:escrever", "ler"},
}


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def create_user(conn: sqlite3.Connection, nome: str, papel: str) -> str:
    if papel not in PERMISSIONS:
        raise ValueError("papel inválido")
    key = "gp_" + secrets.token_urlsafe(32)
    conn.execute("INSERT INTO usuarios (nome, papel, key_hash) VALUES (?, ?, ?)", (nome, papel, hash_key(key)))
    return key


def authenticate(conn: sqlite3.Connection, key: str):
    if not key:
        return None
    digest = hash_key(key)
    row = conn.execute("SELECT * FROM usuarios WHERE key_hash = ? AND ativo = 1", (digest,)).fetchone()
    if row and hmac.compare_digest(row["key_hash"], digest):
        return dict(row)
    return None


def allowed(user: dict, permission: str) -> bool:
    return permission in PERMISSIONS.get(user["papel"], set())


def audit(conn: sqlite3.Connection, user_id, acao: str, **detalhe):
    conn.execute("INSERT INTO auditoria (usuario_id, acao, detalhe) VALUES (?, ?, ?)",
                 (user_id, acao, json.dumps(detalhe, ensure_ascii=False)))
