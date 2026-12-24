from datetime import datetime

import pytest
from lxml import etree

from app import agenda, db, sales, signing, stock
from app.nfe import NS, build_xml, chave_acesso, dv_mod11, valida_chave
from scripts.gerar_certificado_teste import generate


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "t.db")
    db.init(c)
    c.execute("INSERT INTO produtos (sku, nome, ncm, preco_centavos, aliquota_icms, estoque, estoque_minimo) "
              "VALUES ('CAN-01', 'Caneta azul', '96081000', 250, 18, 10, 3)")
    c.execute("INSERT INTO produtos (sku, nome, ncm, preco_centavos, aliquota_icms, estoque, estoque_minimo) "
              "VALUES ('CAD-01', 'Caderno', '48202000', 1990, 12, 2, 5)")
    return c


# ---------- chave de acesso ----------
def test_dv_known_key():
    # chave de exemplo publicada em material técnico da NF-e; o DV correto é 5
    assert dv_mod11("5206043300991100250655012000000780026730161") == 5


def test_dv_rest_0_or_1_gives_zero():
    for base in ("0" * 43, "1" * 43):
        assert dv_mod11(base) in range(10)
    assert dv_mod11("0" * 43) == 0


def test_chave_layout():
    ch = chave_acesso("52", datetime(2026, 12, 24), "11222333000181", 1, 42, cnf="12345678")
    assert len(ch) == 44 and valida_chave(ch)
    assert ch[:2] == "52" and ch[2:6] == "2612" and ch[6:20] == "11222333000181"
    assert ch[20:22] == "55" and ch[22:25] == "001" and ch[25:34] == "000000042" and ch[35:43] == "12345678"
    assert not valida_chave(ch[:-1] + str((int(ch[-1]) + 1) % 10))


# ---------- estoque ----------
def test_stock_cannot_go_negative(conn):
    with pytest.raises(stock.StockError):
        stock.move(conn, 1, "saida", 11)
    assert conn.execute("SELECT estoque FROM produtos WHERE id = 1").fetchone()[0] == 10
    assert stock.move(conn, 1, "saida", 10) == 0
    assert stock.move(conn, 1, "entrada", 5) == 5
    assert [m["quantidade"] for m in stock.history(conn, 1)] == [5, -10]


def test_low_stock_alert(conn):
    assert [p["sku"] for p in stock.low_stock(conn)] == ["CAD-01"]


def test_sale_is_atomic(conn):
    with pytest.raises(sales.SaleError):
        sales.create(conn, [{"produto_id": 1, "quantidade": 2}, {"produto_id": 2, "quantidade": 3}])
    assert conn.execute("SELECT estoque FROM produtos WHERE id = 1").fetchone()[0] == 10   # nada foi baixado
    assert conn.execute("SELECT COUNT(*) FROM vendas").fetchone()[0] == 0


# ---------- totais ----------
def test_invoice_totals(conn):
    v = sales.create(conn, [{"produto_id": 1, "quantidade": 4}, {"produto_id": 2, "quantidade": 1}])
    assert v["total_centavos"] == 4 * 250 + 1990
    assert v["icms_centavos"] == round(1000 * 0.18) + round(1990 * 0.12)
    _, xml = build_xml(v, None, 1)
    tot = xml.find(f".//{{{NS}}}ICMSTot")
    assert tot.findtext(f"{{{NS}}}vProd") == "29.90" and tot.findtext(f"{{{NS}}}vNF") == "29.90"
    assert tot.findtext(f"{{{NS}}}vICMS") == "4.19"
    assert len(xml.findall(f".//{{{NS}}}det")) == 2


def test_cancel_returns_stock(conn):
    v = sales.create(conn, [{"produto_id": 1, "quantidade": 3}])
    sales.cancel(conn, v["id"])
    assert conn.execute("SELECT estoque FROM produtos WHERE id = 1").fetchone()[0] == 10


# ---------- assinatura ----------
def test_xml_signature_verifies_and_detects_tampering(conn, tmp_path):
    pfx = generate(str(tmp_path / "c.pfx"), "senha")
    key, cert = signing.load_pfx(pfx, "senha")
    v = sales.create(conn, [{"produto_id": 1, "quantidade": 1}])
    chave, xml = build_xml(v, None, 7)
    signing.sign(xml, key, cert)
    text = etree.tostring(xml)
    assert signing.verify(text)
    assert xml.find(f"{{{NS}}}infNFe").get("Id") == f"NFe{chave}"
    assert signing.verify(text.replace(b"<vNF>2.50</vNF>", b"<vNF>0.01</vNF>")) is False


# ---------- agenda ----------
def test_agenda_conflicts(conn):
    agenda.create(conn, "Consulta", "Sala 1", "2026-12-24T09:00", "2026-12-24T10:00")
    with pytest.raises(agenda.AgendaError):
        agenda.create(conn, "Retorno", "Sala 1", "2026-12-24T09:30", "2026-12-24T10:30")
    agenda.create(conn, "Retorno", "Sala 1", "2026-12-24T10:00", "2026-12-24T11:00")    # encosta, não sobrepõe
    agenda.create(conn, "Consulta", "Sala 2", "2026-12-24T09:30", "2026-12-24T10:30")   # outro recurso
    a = agenda.create(conn, "Avaliação", "Sala 3", "2026-12-24T14:00", "2026-12-24T15:00")
    agenda.set_status(conn, a["id"], "cancelado")
    agenda.create(conn, "Encaixe", "Sala 3", "2026-12-24T14:00", "2026-12-24T15:00")     # horário liberado
    with pytest.raises(agenda.AgendaError):
        agenda.create(conn, "Erro", "Sala 4", "2026-12-24T15:00", "2026-12-24T14:00")
    assert len(agenda.day(conn, "2026-12-24")) == 5
