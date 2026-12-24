"""Banco SQLite: esquema e conexão. Todas as consultas usam parâmetros (?), nunca concatenação."""
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from . import config

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS usuarios (
    id INTEGER PRIMARY KEY, nome TEXT NOT NULL, papel TEXT NOT NULL CHECK (papel IN ('admin','operador')),
    key_hash TEXT NOT NULL UNIQUE, ativo INTEGER NOT NULL DEFAULT 1, criado_em TEXT DEFAULT (datetime('now','localtime')));
CREATE TABLE IF NOT EXISTS produtos (
    id INTEGER PRIMARY KEY, sku TEXT NOT NULL UNIQUE, nome TEXT NOT NULL, ncm TEXT NOT NULL DEFAULT '00000000',
    cfop TEXT NOT NULL DEFAULT '5102', unidade TEXT NOT NULL DEFAULT 'UN', preco_centavos INTEGER NOT NULL CHECK (preco_centavos >= 0),
    aliquota_icms REAL NOT NULL DEFAULT 18.0, estoque INTEGER NOT NULL DEFAULT 0 CHECK (estoque >= 0),
    estoque_minimo INTEGER NOT NULL DEFAULT 5, ativo INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS movimentos (
    id INTEGER PRIMARY KEY, produto_id INTEGER NOT NULL REFERENCES produtos(id), tipo TEXT NOT NULL CHECK (tipo IN ('entrada','saida','ajuste')),
    quantidade INTEGER NOT NULL, saldo_apos INTEGER NOT NULL, motivo TEXT, venda_id INTEGER, usuario_id INTEGER,
    criado_em TEXT DEFAULT (datetime('now','localtime')));
CREATE TABLE IF NOT EXISTS clientes (
    id INTEGER PRIMARY KEY, nome TEXT NOT NULL, documento TEXT NOT NULL, email TEXT, telefone TEXT,
    logradouro TEXT, numero TEXT, bairro TEXT, cmun TEXT, municipio TEXT, uf TEXT, cep TEXT);
CREATE TABLE IF NOT EXISTS vendas (
    id INTEGER PRIMARY KEY, cliente_id INTEGER REFERENCES clientes(id), total_centavos INTEGER NOT NULL,
    icms_centavos INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'concluida', usuario_id INTEGER,
    criado_em TEXT DEFAULT (datetime('now','localtime')));
CREATE TABLE IF NOT EXISTS venda_itens (
    id INTEGER PRIMARY KEY, venda_id INTEGER NOT NULL REFERENCES vendas(id), produto_id INTEGER NOT NULL REFERENCES produtos(id),
    quantidade INTEGER NOT NULL CHECK (quantidade > 0), preco_centavos INTEGER NOT NULL, aliquota_icms REAL NOT NULL);
CREATE TABLE IF NOT EXISTS notas (
    id INTEGER PRIMARY KEY, venda_id INTEGER NOT NULL UNIQUE REFERENCES vendas(id), numero INTEGER NOT NULL, serie INTEGER NOT NULL,
    chave TEXT NOT NULL UNIQUE, xml TEXT NOT NULL, assinada INTEGER NOT NULL DEFAULT 0, criado_em TEXT DEFAULT (datetime('now','localtime')));
CREATE TABLE IF NOT EXISTS agendamentos (
    id INTEGER PRIMARY KEY, cliente_id INTEGER REFERENCES clientes(id), servico TEXT NOT NULL, recurso TEXT NOT NULL,
    inicio TEXT NOT NULL, fim TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'agendado'
    CHECK (status IN ('agendado','confirmado','concluido','cancelado')), observacao TEXT);
CREATE TABLE IF NOT EXISTS auditoria (
    id INTEGER PRIMARY KEY, usuario_id INTEGER, acao TEXT NOT NULL, detalhe TEXT, criado_em TEXT DEFAULT (datetime('now','localtime')));
CREATE INDEX IF NOT EXISTS ix_mov_produto ON movimentos(produto_id);
CREATE INDEX IF NOT EXISTS ix_agenda_recurso ON agendamentos(recurso, inicio);
"""


def connect(path: Path | str | None = None) -> sqlite3.Connection:
    p = Path(path or config.DB_PATH)
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(p, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def init(conn: sqlite3.Connection):
    conn.executescript(SCHEMA)


@contextmanager
def transaction(conn: sqlite3.Connection):
    """Transação explícita: ou tudo é gravado, ou nada."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
