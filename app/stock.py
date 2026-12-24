"""Estoque: entradas, saídas, ajustes e histórico. O saldo nunca fica negativo."""
import sqlite3

from .db import transaction


class StockError(Exception):
    pass


def move(conn: sqlite3.Connection, produto_id: int, tipo: str, quantidade: int, motivo: str = "",
         usuario_id=None, venda_id=None, _in_tx: bool = False) -> int:
    """Registra um movimento e devolve o novo saldo.

    entrada: soma; saida: subtrai; ajuste: define o saldo absoluto (inventário).
    """
    if tipo not in ("entrada", "saida", "ajuste"):
        raise StockError("tipo inválido")
    if quantidade < 0 or (tipo != "ajuste" and quantidade == 0):
        raise StockError("quantidade inválida")

    def _do():
        row = conn.execute("SELECT estoque FROM produtos WHERE id = ? AND ativo = 1", (produto_id,)).fetchone()
        if not row:
            raise StockError("produto não encontrado")
        atual = row["estoque"]
        novo = atual + quantidade if tipo == "entrada" else atual - quantidade if tipo == "saida" else quantidade
        if novo < 0:
            raise StockError(f"estoque insuficiente (saldo {atual}, pedido {quantidade})")
        conn.execute("UPDATE produtos SET estoque = ? WHERE id = ?", (novo, produto_id))
        delta = novo - atual
        conn.execute("INSERT INTO movimentos (produto_id, tipo, quantidade, saldo_apos, motivo, venda_id, usuario_id) "
                     "VALUES (?, ?, ?, ?, ?, ?, ?)", (produto_id, tipo, delta, novo, motivo, venda_id, usuario_id))
        return novo

    if _in_tx:
        return _do()
    with transaction(conn):
        return _do()


def history(conn: sqlite3.Connection, produto_id: int, limit: int = 100) -> list[dict]:
    rows = conn.execute("SELECT * FROM movimentos WHERE produto_id = ? ORDER BY id DESC LIMIT ?", (produto_id, limit))
    return [dict(r) for r in rows]


def low_stock(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT id, sku, nome, estoque, estoque_minimo FROM produtos "
                        "WHERE ativo = 1 AND estoque <= estoque_minimo ORDER BY estoque ASC")
    return [dict(r) for r in rows]
