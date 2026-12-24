"""API HTTP (FastAPI). Autenticação pelo cabeçalho X-API-Key; cada rota exige uma permissão."""
from __future__ import annotations

import sqlite3
from datetime import date

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, Response

from . import agenda, config, db, sales, security, signing, stock
from .nfe import build_xml
from .schemas import AgendamentoIn, ClienteIn, MovimentoIn, ProdutoIn, StatusIn, UsuarioIn, VendaIn


def create_app(db_path=None) -> FastAPI:
    conn = db.connect(db_path)
    db.init(conn)
    app = FastAPI(title="Gestão Pro", version="0.1.0")
    app.state.conn = conn

    @app.middleware("http")
    async def headers(request, call_next):
        resp = await call_next(request)
        resp.headers.update({"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY",
                             "Referrer-Policy": "no-referrer",
                             "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                                                        "script-src 'self' 'unsafe-inline'"})
        return resp

    def user(x_api_key: str = Header(default="")) -> dict:
        u = security.authenticate(conn, x_api_key)
        if not u:
            raise HTTPException(401, "chave de API inválida")
        return u

    def need(permission: str):
        def dep(u: dict = Depends(user)) -> dict:
            if not security.allowed(u, permission):
                raise HTTPException(403, "sem permissão para esta ação")
            return u
        return dep

    def fail(e: Exception, code: int = 400):
        raise HTTPException(code, str(e))

    @app.get("/")
    def index():
        return FileResponse(config.BASE_DIR / "static" / "index.html")

    @app.get("/health")
    def health():
        return {"ok": True}

    # ---------- usuários ----------
    @app.post("/usuarios", status_code=201)
    def novo_usuario(body: UsuarioIn, u=Depends(need("usuarios:gerir"))):
        key = security.create_user(conn, body.nome, body.papel)
        security.audit(conn, u["id"], "usuario_criado", nome=body.nome, papel=body.papel)
        return {"api_key": key, "aviso": "guarde esta chave: ela não será mostrada de novo"}

    @app.get("/me")
    def me(u=Depends(user)):
        return {"nome": u["nome"], "papel": u["papel"]}

    # ---------- produtos e estoque ----------
    @app.get("/produtos")
    def produtos(u=Depends(need("ler"))):
        return [dict(r) for r in conn.execute("SELECT * FROM produtos WHERE ativo = 1 ORDER BY nome")]

    @app.post("/produtos", status_code=201)
    def novo_produto(body: ProdutoIn, u=Depends(need("produtos:escrever"))):
        try:
            cur = conn.execute("INSERT INTO produtos (sku, nome, ncm, cfop, unidade, preco_centavos, aliquota_icms, "
                               "estoque_minimo) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                               (body.sku, body.nome, body.ncm, body.cfop, body.unidade, body.preco_centavos,
                                body.aliquota_icms, body.estoque_minimo))
        except sqlite3.IntegrityError:
            fail(ValueError("SKU já cadastrado"), 409)
        security.audit(conn, u["id"], "produto_criado", sku=body.sku)
        return dict(conn.execute("SELECT * FROM produtos WHERE id = ?", (cur.lastrowid,)).fetchone())

    @app.post("/estoque/movimentos", status_code=201)
    def movimentar(body: MovimentoIn, u=Depends(need("estoque:mover"))):
        try:
            saldo = stock.move(conn, body.produto_id, body.tipo, body.quantidade, body.motivo, usuario_id=u["id"])
        except stock.StockError as e:
            fail(e, 409)
        security.audit(conn, u["id"], f"estoque_{body.tipo}", produto_id=body.produto_id, quantidade=body.quantidade)
        return {"saldo": saldo}

    @app.get("/estoque/{produto_id}/historico")
    def historico(produto_id: int, u=Depends(need("ler"))):
        return stock.history(conn, produto_id)

    @app.get("/estoque/alertas")
    def alertas(u=Depends(need("ler"))):
        return stock.low_stock(conn)

    # ---------- clientes ----------
    @app.get("/clientes")
    def clientes(u=Depends(need("ler"))):
        return [dict(r) for r in conn.execute("SELECT * FROM clientes ORDER BY nome")]

    @app.post("/clientes", status_code=201)
    def novo_cliente(body: ClienteIn, u=Depends(need("clientes:escrever"))):
        d = body.model_dump()          # nomes de coluna vêm do esquema, nunca do usuário; valores vão por parâmetro
        cur = conn.execute(f"INSERT INTO clientes ({', '.join(d)}) VALUES ({', '.join('?' * len(d))})", tuple(d.values()))
        security.audit(conn, u["id"], "cliente_criado", id=cur.lastrowid)
        return {"id": cur.lastrowid, **d}

    # ---------- vendas e NF-e ----------
    @app.post("/vendas", status_code=201)
    def nova_venda(body: VendaIn, u=Depends(need("vendas:criar"))):
        try:
            v = sales.create(conn, [i.model_dump() for i in body.itens], body.cliente_id, u["id"])
        except sales.SaleError as e:
            fail(e, 409)
        security.audit(conn, u["id"], "venda_criada", venda_id=v["id"], total=v["total_centavos"])
        return v

    @app.get("/vendas/{venda_id}")
    def ver_venda(venda_id: int, u=Depends(need("ler"))):
        try:
            return sales.get(conn, venda_id)
        except sales.SaleError as e:
            fail(e, 404)

    @app.post("/vendas/{venda_id}/cancelar")
    def cancelar(venda_id: int, u=Depends(need("vendas:cancelar"))):
        try:
            sales.cancel(conn, venda_id, u["id"])
        except sales.SaleError as e:
            fail(e, 409)
        security.audit(conn, u["id"], "venda_cancelada", venda_id=venda_id)
        return {"ok": True}

    @app.post("/vendas/{venda_id}/nfe", status_code=201)
    def emitir(venda_id: int, u=Depends(need("notas:emitir"))):
        if conn.execute("SELECT 1 FROM notas WHERE venda_id = ?", (venda_id,)).fetchone():
            fail(ValueError("esta venda já tem NF-e"), 409)
        try:
            venda = sales.get(conn, venda_id)
        except sales.SaleError as e:
            fail(e, 404)
        if venda["status"] != "concluida":
            fail(ValueError("venda cancelada"), 409)
        cliente = None
        if venda["cliente_id"]:
            row = conn.execute("SELECT * FROM clientes WHERE id = ?", (venda["cliente_id"],)).fetchone()
            cliente = dict(row) if row else None
        with db.transaction(conn):
            numero = (conn.execute("SELECT MAX(numero) FROM notas WHERE serie = ?", (config.SERIE,)).fetchone()[0] or 0) + 1
            chave, xml = build_xml(venda, cliente, numero)
            assinada = False
            if config.CERT_PATH:
                key, cert = signing.load_pfx(config.CERT_PATH, config.CERT_PASSWORD)
                signing.sign(xml, key, cert)
                assinada = True
            from lxml import etree
            texto = etree.tostring(xml, encoding="unicode")
            conn.execute("INSERT INTO notas (venda_id, numero, serie, chave, xml, assinada) VALUES (?, ?, ?, ?, ?, ?)",
                         (venda_id, numero, config.SERIE, chave, texto, int(assinada)))
        security.audit(conn, u["id"], "nfe_gerada", venda_id=venda_id, chave=chave, assinada=assinada)
        return {"numero": numero, "serie": config.SERIE, "chave": chave, "assinada": assinada,
                "ambiente": "homologacao" if config.TP_AMB == "2" else "producao",
                "aviso": "XML gerado localmente; a autorização exige envio à SEFAZ (roteiro)"}

    @app.get("/notas/{chave}.xml")
    def baixar_xml(chave: str, u=Depends(need("ler"))):
        if not (len(chave) == 44 and chave.isdigit()):
            fail(ValueError("chave inválida"))
        row = conn.execute("SELECT xml FROM notas WHERE chave = ?", (chave,)).fetchone()
        if not row:
            fail(ValueError("nota não encontrada"), 404)
        return Response(row["xml"], media_type="application/xml")

    # ---------- agenda ----------
    @app.post("/agenda", status_code=201)
    def agendar(body: AgendamentoIn, u=Depends(need("agenda:escrever"))):
        try:
            a = agenda.create(conn, body.servico, body.recurso, body.inicio, body.fim, body.cliente_id, body.observacao)
        except agenda.AgendaError as e:
            fail(e, 409)
        security.audit(conn, u["id"], "agendamento_criado", id=a["id"], recurso=a["recurso"])
        return a

    @app.get("/agenda")
    def agenda_dia(data: str | None = None, u=Depends(need("ler"))):
        return agenda.day(conn, data or date.today().isoformat())

    @app.post("/agenda/{ag_id}/status")
    def agenda_status(ag_id: int, body: StatusIn, u=Depends(need("agenda:escrever"))):
        try:
            agenda.set_status(conn, ag_id, body.status)
        except agenda.AgendaError as e:
            fail(e, 404)
        return {"ok": True}

    # ---------- painel e auditoria ----------
    @app.get("/painel")
    def painel(data: str | None = None, u=Depends(need("ler"))):
        dia = data or date.today().isoformat()
        v = conn.execute("SELECT COUNT(*) AS qtd, COALESCE(SUM(total_centavos), 0) AS total FROM vendas "
                         "WHERE status = 'concluida' AND substr(criado_em, 1, 10) = ?", (dia,)).fetchone()
        return {"data": dia, "vendas": {"quantidade": v["qtd"], "total_centavos": v["total"]},
                "estoque_baixo": stock.low_stock(conn), "agenda": agenda.day(conn, dia)}

    @app.get("/auditoria")
    def auditoria(u=Depends(need("auditoria:ler"))):
        return [dict(r) for r in conn.execute("SELECT * FROM auditoria ORDER BY id DESC LIMIT 200")]

    return app


app = create_app()
