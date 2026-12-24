from datetime import date

from fastapi.testclient import TestClient

from app import security
from app.main import create_app


def setup(tmp_path):
    app = create_app(tmp_path / "api.db")
    admin = security.create_user(app.state.conn, "Admin", "admin")
    op = security.create_user(app.state.conn, "Operador", "operador")
    return TestClient(app), {"X-API-Key": admin}, {"X-API-Key": op}


def test_auth_and_roles(tmp_path):
    c, admin, op = setup(tmp_path)
    assert c.get("/produtos").status_code == 401
    prod = {"sku": "P1", "nome": "Produto 1", "preco_centavos": 1000, "estoque_minimo": 2}
    assert c.post("/produtos", headers=op, json=prod).status_code == 403          # operador não cadastra produto
    assert c.post("/produtos", headers=admin, json=prod).status_code == 201
    assert c.post("/produtos", headers=admin, json={**prod, "sku": "x' OR 1=1--"}).status_code == 422


def test_full_flow(tmp_path):
    c, admin, op = setup(tmp_path)
    pid = c.post("/produtos", headers=admin, json={"sku": "P1", "nome": "Produto 1", "preco_centavos": 1500}).json()["id"]
    assert c.post("/estoque/movimentos", headers=op, json={"produto_id": pid, "tipo": "entrada", "quantidade": 6}).json() == {"saldo": 6}
    assert c.post("/estoque/movimentos", headers=op, json={"produto_id": pid, "tipo": "saida", "quantidade": 9}).status_code == 409
    cid = c.post("/clientes", headers=op, json={"nome": "Cliente Teste", "documento": "123.456.789-09"}).json()["id"]
    venda = c.post("/vendas", headers=op, json={"cliente_id": cid, "itens": [{"produto_id": pid, "quantidade": 2}]}).json()
    assert venda["total_centavos"] == 3000
    nota = c.post(f"/vendas/{venda['id']}/nfe", headers=op).json()
    assert len(nota["chave"]) == 44 and nota["numero"] == 1
    xml = c.get(f"/notas/{nota['chave']}.xml", headers=op).text
    assert "<vNF>30.00</vNF>" in xml and "HOMOLOGACAO" in xml
    hoje = date.today().isoformat()
    assert c.post("/agenda", headers=op, json={"servico": "Entrega", "recurso": "Van", "inicio": f"{hoje}T09:00",
                                              "fim": f"{hoje}T10:00", "cliente_id": cid}).status_code == 201
    painel = c.get("/painel", headers=op).json()
    assert painel["vendas"] == {"quantidade": 1, "total_centavos": 3000}
    assert painel["estoque_baixo"][0]["estoque"] == 4 and len(painel["agenda"]) == 1
    assert c.get("/auditoria", headers=op).status_code == 403
    acoes = [a["acao"] for a in c.get("/auditoria", headers=admin).json()]
    assert "nfe_gerada" in acoes and "venda_criada" in acoes
