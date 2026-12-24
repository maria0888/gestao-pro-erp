"""NF-e modelo 55, leiaute 4.00: chave de acesso e montagem do XML.

O XML segue os nomes de campo do leiaute 4.00 (ide, emit, dest, det/prod, imposto, total/ICMSTot, transp, pag).
Para autorização real, o XML assinado precisa ser enviado ao web service da SEFAZ (NFeAutorizacao4)
com certificado ICP-Brasil, o que está no roteiro do projeto.
"""
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

from lxml import etree

from . import config
from .sales import item_icms, totals

NS = "http://www.portalfiscal.inf.br/nfe"
BRT = timezone(timedelta(hours=-3))


def dv_mod11(digits: str) -> int:
    """Dígito verificador da chave: pesos 2 a 9 da direita para a esquerda; resto 0 ou 1 => DV 0."""
    if len(digits) != 43 or not digits.isdigit():
        raise ValueError("a base da chave precisa ter 43 dígitos")
    total, peso = 0, 2
    for d in reversed(digits):
        total += int(d) * peso
        peso = 2 if peso == 9 else peso + 1
    resto = total % 11
    return 0 if resto < 2 else 11 - resto


def chave_acesso(cuf: str, emissao: datetime, cnpj: str, serie: int, numero: int, tp_emis: str = "1",
                 cnf: str | None = None) -> str:
    """cUF(2) AAMM(4) CNPJ(14) mod(2) série(3) nNF(9) tpEmis(1) cNF(8) DV(1) = 44 dígitos."""
    cnf = cnf or f"{random.SystemRandom().randint(0, 99_999_999):08d}"
    base = f"{int(cuf):02d}{emissao:%y%m}{int(cnpj):014d}55{serie:03d}{numero:09d}{tp_emis}{cnf}"
    return base + str(dv_mod11(base))


def valida_chave(chave: str) -> bool:
    return len(chave) == 44 and chave.isdigit() and dv_mod11(chave[:43]) == int(chave[43])


def _money(centavos: int) -> str:
    return f"{centavos / 100:.2f}"


def _sub(parent, tag, text=None, **attrs):
    el = etree.SubElement(parent, f"{{{NS}}}{tag}", **attrs)
    if text is not None:
        el.text = str(text)
    return el


def build_xml(venda: dict, cliente: dict | None, numero: int, emissao: datetime | None = None,
              cnf: str | None = None) -> tuple[str, etree._Element]:
    emissao = emissao or datetime.now(BRT)
    e = config.EMIT
    chave = chave_acesso(config.CUF, emissao, e["CNPJ"], config.SERIE, numero, "1", cnf)

    nfe = etree.Element(f"{{{NS}}}NFe", nsmap={None: NS})
    inf = _sub(nfe, "infNFe", versao="4.00", Id=f"NFe{chave}")

    ide = _sub(inf, "ide")
    for tag, val in [("cUF", config.CUF), ("cNF", chave[35:43]), ("natOp", "VENDA DE MERCADORIA"), ("mod", "55"),
                     ("serie", config.SERIE), ("nNF", numero), ("dhEmi", emissao.isoformat(timespec="seconds")),
                     ("tpNF", "1"), ("idDest", "1"), ("cMunFG", e["cMun"]), ("tpImp", "1"), ("tpEmis", "1"),
                     ("cDV", chave[-1]), ("tpAmb", config.TP_AMB), ("finNFe", "1"), ("indFinal", "1"), ("indPres", "1"),
                     ("procEmi", "0"), ("verProc", "gestao-pro-0.1")]:
        _sub(ide, tag, val)

    emit = _sub(inf, "emit")
    _sub(emit, "CNPJ", e["CNPJ"])
    _sub(emit, "xNome", e["xNome"])
    end = _sub(emit, "enderEmit")
    for tag in ("xLgr", "nro", "xBairro", "cMun", "xMun", "UF", "CEP"):
        _sub(end, tag, e[tag])
    _sub(end, "cPais", "1058")
    _sub(end, "xPais", "BRASIL")
    _sub(emit, "IE", e["IE"])
    _sub(emit, "CRT", e["CRT"])

    if cliente:
        dest = _sub(inf, "dest")
        doc = "".join(ch for ch in cliente["documento"] if ch.isdigit())
        _sub(dest, "CNPJ" if len(doc) == 14 else "CPF", doc)
        _sub(dest, "xNome", "NF-E EMITIDA EM AMBIENTE DE HOMOLOGACAO - SEM VALOR FISCAL"
             if config.TP_AMB == "2" else cliente["nome"])
        if cliente.get("logradouro"):
            ed = _sub(dest, "enderDest")
            for tag, key in [("xLgr", "logradouro"), ("nro", "numero"), ("xBairro", "bairro"), ("cMun", "cmun"),
                             ("xMun", "municipio"), ("UF", "uf"), ("CEP", "cep")]:
                _sub(ed, tag, cliente.get(key) or "")
        _sub(dest, "indIEDest", "9")

    for n, it in enumerate(venda["itens"], start=1):
        v_prod = it["quantidade"] * it["preco_centavos"]
        det = _sub(inf, "det", nItem=str(n))
        prod = _sub(det, "prod")
        for tag, val in [("cProd", it["sku"]), ("cEAN", "SEM GTIN"), ("xProd", it["nome"]), ("NCM", it["ncm"]),
                         ("CFOP", it["cfop"]), ("uCom", it["unidade"]), ("qCom", f"{it['quantidade']:.4f}"),
                         ("vUnCom", f"{it['preco_centavos'] / 100:.10f}"), ("vProd", _money(v_prod)),
                         ("cEANTrib", "SEM GTIN"), ("uTrib", it["unidade"]), ("qTrib", f"{it['quantidade']:.4f}"),
                         ("vUnTrib", f"{it['preco_centavos'] / 100:.10f}"), ("indTot", "1")]:
            _sub(prod, tag, val)
        imp = _sub(det, "imposto")
        icms00 = _sub(_sub(imp, "ICMS"), "ICMS00")
        for tag, val in [("orig", "0"), ("CST", "00"), ("modBC", "3"), ("vBC", _money(v_prod)),
                         ("pICMS", f"{it['aliquota_icms']:.2f}"), ("vICMS", _money(item_icms(v_prod, it['aliquota_icms'])))]:
            _sub(icms00, tag, val)

    t = totals(venda["itens"])
    tot = _sub(_sub(inf, "total"), "ICMSTot")
    for tag, val in [("vBC", t["vBC"]), ("vICMS", t["vICMS"]), ("vICMSDeson", 0), ("vFCP", 0), ("vBCST", 0), ("vST", 0),
                     ("vFCPST", 0), ("vFCPSTRet", 0), ("vProd", t["vProd"]), ("vFrete", 0), ("vSeg", 0), ("vDesc", 0),
                     ("vII", 0), ("vIPI", 0), ("vIPIDevol", 0), ("vPIS", 0), ("vCOFINS", 0), ("vOutro", 0), ("vNF", t["vNF"])]:
        _sub(tot, tag, _money(val))

    _sub(_sub(inf, "transp"), "modFrete", "9")
    det_pag = _sub(_sub(inf, "pag"), "detPag")
    _sub(det_pag, "tPag", "01")
    _sub(det_pag, "vPag", _money(t["vNF"]))
    return chave, nfe
