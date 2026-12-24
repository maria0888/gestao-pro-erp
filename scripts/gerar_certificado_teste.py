"""Gera um certificado A1 AUTOASSINADO, só para testes locais.

Ele imita o formato de um e-CNPJ (nome da empresa + CNPJ no CN), mas NÃO é ICP-Brasil
e NÃO é aceito pela SEFAZ. Para emitir de verdade, use um certificado A1 comprado
de uma autoridade certificadora credenciada.

Uso: python scripts/gerar_certificado_teste.py certificado_teste.pfx senha-de-teste
"""
import sys
from datetime import datetime, timedelta, timezone

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID


def generate(path: str, password: str, cnpj: str = "11222333000181", nome: str = "EMPRESA DEMONSTRACAO LTDA"):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([
        x509.NameAttribute(NameOID.COUNTRY_NAME, "BR"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "CERTIFICADO DE TESTE - SEM VALIDADE"),
        x509.NameAttribute(NameOID.COMMON_NAME, f"{nome}:{cnpj}"),
    ])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(minutes=5))
            .not_valid_after(now + timedelta(days=365))
            .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=True, key_encipherment=True,
                                         data_encipherment=False, key_agreement=False, key_cert_sign=False,
                                         crl_sign=False, encipher_only=False, decipher_only=False), critical=True)
            .sign(key, hashes.SHA256()))
    data = pkcs12.serialize_key_and_certificates(b"teste", key, cert, None,
                                                 serialization.BestAvailableEncryption(password.encode()))
    with open(path, "wb") as fh:
        fh.write(data)
    return path


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "certificado_teste.pfx"
    pwd = sys.argv[2] if len(sys.argv) > 2 else "senha-de-teste"
    generate(out, pwd)
    print(f"certificado de teste salvo em {out}")
