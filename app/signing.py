"""Assinatura digital XMLDSig da NF-e com certificado A1 (padrão ICP-Brasil).

Perfil exigido pela SEFAZ no leiaute 4.00:
- Assinatura envelopada, referência ao Id do infNFe
- Canonicalização C14N 1.0 (inclusiva)
- Resumo SHA-1 e assinatura RSA-SHA1, com o certificado X.509 em KeyInfo

Implementado direto com lxml + cryptography para seguir esse perfil exatamente
(bibliotecas genéricas costumam recusar SHA-1).
"""
from __future__ import annotations

import base64
import hashlib

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.serialization import pkcs12
from lxml import etree

DS = "http://www.w3.org/2000/09/xmldsig#"
C14N = "http://www.w3.org/TR/2001/REC-xml-c14n-20010315"
NFE_NS = "http://www.portalfiscal.inf.br/nfe"


class SignatureError(Exception):
    pass


def load_pfx(path: str, password: str):
    with open(path, "rb") as fh:
        key, cert, _ = pkcs12.load_key_and_certificates(fh.read(), password.encode() if password else None)
    if key is None or cert is None:
        raise SignatureError("o arquivo .pfx não tem chave privada e certificado")
    return key, cert


def _c14n(el) -> bytes:
    return etree.tostring(el, method="c14n", exclusive=False, with_comments=False)


def _ds(parent, tag, text=None, **attrs):
    el = etree.SubElement(parent, f"{{{DS}}}{tag}", **attrs)
    if text is not None:
        el.text = text
    return el


def sign(nfe: etree._Element, key, cert) -> etree._Element:
    inf = nfe.find(f"{{{NFE_NS}}}infNFe")
    if inf is None or not inf.get("Id"):
        raise SignatureError("infNFe com Id não encontrado")
    digest = base64.b64encode(hashlib.sha1(_c14n(inf)).digest()).decode()

    sig = etree.SubElement(nfe, f"{{{DS}}}Signature", nsmap={None: DS})
    si = _ds(sig, "SignedInfo")
    _ds(si, "CanonicalizationMethod", Algorithm=C14N)
    _ds(si, "SignatureMethod", Algorithm=f"{DS}rsa-sha1")
    ref = _ds(si, "Reference", URI=f"#{inf.get('Id')}")
    tr = _ds(ref, "Transforms")
    _ds(tr, "Transform", Algorithm=f"{DS}enveloped-signature")
    _ds(tr, "Transform", Algorithm=C14N)
    _ds(ref, "DigestMethod", Algorithm=f"{DS}sha1")
    _ds(ref, "DigestValue", digest)

    signature = key.sign(_c14n(si), padding.PKCS1v15(), hashes.SHA1())
    _ds(sig, "SignatureValue", base64.b64encode(signature).decode())
    der = cert.public_bytes(serialization.Encoding.DER)
    _ds(_ds(_ds(sig, "KeyInfo"), "X509Data"), "X509Certificate", base64.b64encode(der).decode())
    return nfe


def verify(xml: bytes | str) -> bool:
    """Confere resumo e assinatura usando o certificado embutido. Qualquer alteração no infNFe invalida."""
    root = etree.fromstring(xml.encode() if isinstance(xml, str) else xml)
    inf = root.find(f"{{{NFE_NS}}}infNFe")
    sig = root.find(f"{{{DS}}}Signature")
    if inf is None or sig is None:
        return False
    si = sig.find(f"{{{DS}}}SignedInfo")
    ref = si.find(f"{{{DS}}}Reference")
    if ref.get("URI") != f"#{inf.get('Id')}":
        return False
    expected = base64.b64encode(hashlib.sha1(_c14n(inf)).digest()).decode()
    if ref.findtext(f"{{{DS}}}DigestValue") != expected:
        return False
    cert = x509.load_der_x509_certificate(base64.b64decode(sig.findtext(f".//{{{DS}}}X509Certificate")))
    try:
        cert.public_key().verify(base64.b64decode(sig.findtext(f"{{{DS}}}SignatureValue")), _c14n(si),
                                 padding.PKCS1v15(), hashes.SHA1())
        return True
    except InvalidSignature:
        return False
