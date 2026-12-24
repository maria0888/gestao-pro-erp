"""Validação de entrada (Pydantic). Tudo que chega pela API passa por aqui."""
from pydantic import BaseModel, Field, field_validator


class ProdutoIn(BaseModel):
    sku: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9._-]+$")
    nome: str = Field(min_length=2, max_length=120)
    ncm: str = Field(default="00000000", pattern=r"^\d{8}$")
    cfop: str = Field(default="5102", pattern=r"^\d{4}$")
    unidade: str = Field(default="UN", max_length=6)
    preco_centavos: int = Field(ge=0, le=10**10)
    aliquota_icms: float = Field(default=18.0, ge=0, le=40)
    estoque_minimo: int = Field(default=5, ge=0)


class MovimentoIn(BaseModel):
    produto_id: int
    tipo: str = Field(pattern=r"^(entrada|saida|ajuste)$")
    quantidade: int = Field(ge=0, le=10**7)
    motivo: str = Field(default="", max_length=200)


class ClienteIn(BaseModel):
    nome: str = Field(min_length=2, max_length=120)
    documento: str = Field(min_length=11, max_length=18)
    email: str | None = Field(default=None, max_length=120)
    telefone: str | None = Field(default=None, max_length=20)
    logradouro: str | None = None
    numero: str | None = None
    bairro: str | None = None
    cmun: str | None = Field(default=None, pattern=r"^\d{7}$")
    municipio: str | None = None
    uf: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")
    cep: str | None = Field(default=None, pattern=r"^\d{8}$")

    @field_validator("documento")
    @classmethod
    def doc_digits(cls, v: str) -> str:
        digits = "".join(ch for ch in v if ch.isdigit())
        if len(digits) not in (11, 14):
            raise ValueError("CPF deve ter 11 dígitos e CNPJ 14")
        return digits


class ItemIn(BaseModel):
    produto_id: int
    quantidade: int = Field(gt=0, le=10**6)


class VendaIn(BaseModel):
    cliente_id: int | None = None
    itens: list[ItemIn] = Field(min_length=1, max_length=200)


class AgendamentoIn(BaseModel):
    cliente_id: int | None = None
    servico: str = Field(min_length=2, max_length=120)
    recurso: str = Field(min_length=1, max_length=60)
    inicio: str
    fim: str
    observacao: str = Field(default="", max_length=300)


class StatusIn(BaseModel):
    status: str = Field(pattern=r"^(agendado|confirmado|concluido|cancelado)$")


class UsuarioIn(BaseModel):
    nome: str = Field(min_length=2, max_length=80)
    papel: str = Field(pattern=r"^(admin|operador)$")
