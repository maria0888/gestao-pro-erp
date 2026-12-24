"""Vendas: baixa o estoque e calcula totais em centavos (nunca em ponto flutuante).

Impostos SIMPLIFICADOS: aplica a alíquota de ICMS do produto sobre o valor do item.
Não cobre substituição tributária, Simples Nacional, PIS/COFINS, IPI, DIFAL nem reforma tributária.
"""
import sqlite3

from . import stock
from .db import transaction


class SaleError(Exception):
    pass


def item_icms(valor_centavos: int, aliquota: float) -> int:
    return round(valor_centavos * aliquota / 100)


def totals(itens: list[dict]) -> dict:
    """itens: [{"quantidade", "preco_centavos", "aliquota_icms"}]"""
    v_prod = sum(i["quantidade"] * i["preco_centavos"] for i in itens)
    v_icms = sum(item_icms(i["quantidade"] * i["preco_centavos"], i["aliquota_icms"]) for i in itens)
    return {"vProd": v_prod, "vBC": v_prod, "vICMS": v_icms, "vNF": v_prod}


def create(conn: sqlite3.Connection, itens: list[dict], cliente_id=None, usuario_id=None) -> dict:
    """itens: [{"produto_id", "quantidade"}]. Tudo numa transação: se faltar estoque de um item, nada é gravado."""
    if not itens:
        raise SaleError("venda sem itens")
    with transaction(conn):
        linhas = []
        for it in itens:
            if it["quantidade"] <= 0:
                raise SaleError("quantidade inválida")
            p = conn.execute("SELECT * FROM produtos WHERE id = ? AND ativo = 1", (it["produto_id"],)).fetchone()
            if not p:
                raise SaleError(f"produto {it['produto_id']} não encontrado")
            linhas.append({"produto_id": p["id"], "quantidade": it["quantidade"],
                           "preco_centavos": p["preco_centavos"], "aliquota_icms": p["aliquota_icms"]})
        t = totals(linhas)
        cur = conn.execute("INSERT INTO vendas (cliente_id, total_centavos, icms_centavos, usuario_id) VALUES (?, ?, ?, ?)",
                           (cliente_id, t["vNF"], t["vICMS"], usuario_id))
        venda_id = cur.lastrowid
        for ln in linhas:
            conn.execute("INSERT INTO venda_itens (venda_id, produto_id, quantidade, preco_centavos, aliquota_icms) "
                         "VALUES (?, ?, ?, ?, ?)", (venda_id, ln["produto_id"], ln["quantidade"], ln["preco_centavos"],
                                                     ln["aliquota_icms"]))
            try:
                stock.move(conn, ln["produto_id"], "saida", ln["quantidade"], f"venda {venda_id}",
                           usuario_id=usuario_id, venda_id=venda_id, _in_tx=True)
            except stock.StockError as e:
                raise SaleError(str(e)) from e
    return get(conn, venda_id)


def get(conn: sqlite3.Connection, venda_id: int) -> dict:
    v = conn.execute("SELECT * FROM vendas WHERE id = ?", (venda_id,)).fetchone()
    if not v:
        raise SaleError("venda não encontrada")
    itens = conn.execute("SELECT vi.*, p.sku, p.nome, p.ncm, p.cfop, p.unidade FROM venda_itens vi "
                         "JOIN produtos p ON p.id = vi.produto_id WHERE vi.venda_id = ? ORDER BY vi.id", (venda_id,))
    return {**dict(v), "itens": [dict(i) for i in itens]}


def cancel(conn: sqlite3.Connection, venda_id: int, usuario_id=None):
    """Cancela e devolve os itens ao estoque. Venda com nota emitida não é cancelada aqui."""
    with transaction(conn):
        v = conn.execute("SELECT status FROM vendas WHERE id = ?", (venda_id,)).fetchone()
        if not v or v["status"] != "concluida":
            raise SaleError("venda inexistente ou já cancelada")
        if conn.execute("SELECT 1 FROM notas WHERE venda_id = ?", (venda_id,)).fetchone():
            raise SaleError("venda com NF-e emitida: cancele a nota na SEFAZ primeiro")
        for it in conn.execute("SELECT produto_id, quantidade FROM venda_itens WHERE venda_id = ?", (venda_id,)).fetchall():
            stock.move(conn, it["produto_id"], "entrada", it["quantidade"], f"cancelamento venda {venda_id}",
                       usuario_id=usuario_id, venda_id=venda_id, _in_tx=True)
        conn.execute("UPDATE vendas SET status = 'cancelada' WHERE id = ?", (venda_id,))
