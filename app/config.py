"""Configuração por variáveis de ambiente (nada de segredo no código)."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.getenv("GP_DB_PATH", BASE_DIR / "data" / "gestao.db"))
CERT_PATH = os.getenv("GP_CERT_PATH", "")          # certificado A1 (.pfx)
CERT_PASSWORD = os.getenv("GP_CERT_PASSWORD", "")

# Dados do emitente (empresa). Os valores padrão são fictícios, apenas para desenvolvimento.
EMIT = {
    "CNPJ": os.getenv("GP_EMIT_CNPJ", "11222333000181"),
    "xNome": os.getenv("GP_EMIT_NOME", "EMPRESA DEMONSTRACAO LTDA"),
    "IE": os.getenv("GP_EMIT_IE", "123456789"),
    "CRT": os.getenv("GP_EMIT_CRT", "3"),
    "xLgr": os.getenv("GP_EMIT_LOGRADOURO", "RUA EXEMPLO"),
    "nro": os.getenv("GP_EMIT_NUMERO", "100"),
    "xBairro": os.getenv("GP_EMIT_BAIRRO", "CENTRO"),
    "cMun": os.getenv("GP_EMIT_CMUN", "5208707"),
    "xMun": os.getenv("GP_EMIT_MUNICIPIO", "GOIANIA"),
    "UF": os.getenv("GP_EMIT_UF", "GO"),
    "CEP": os.getenv("GP_EMIT_CEP", "74000000"),
}
CUF = os.getenv("GP_CUF", "52")                      # código IBGE da UF do emitente
SERIE = int(os.getenv("GP_SERIE", "1"))
TP_AMB = os.getenv("GP_TP_AMB", "2")                 # 2 = homologação (testes)
LOW_STOCK_DEFAULT = 5
