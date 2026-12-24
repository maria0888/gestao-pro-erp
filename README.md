# Gestão Pro: estoque, vendas, NF-e e agenda para pequenas empresas

![status](https://img.shields.io/badge/status-em%20desenvolvimento-orange)
![python](https://img.shields.io/badge/python-3.12-blue)
![nfe](https://img.shields.io/badge/NF--e-leiaute%204.00-informational)
![licença](https://img.shields.io/badge/licença-MIT-lightgrey)

Sistema de gestão (ERP enxuto) para o dia a dia de uma pequena empresa: cadastro de produtos, entradas e saídas de estoque, vendas, geração e assinatura da NF-e, agenda de atendimentos e um painel com o resumo do dia. Tudo atrás de uma API com controle de acesso por papel e trilha de auditoria.

## Funcionalidades

| Módulo | O que faz |
|---|---|
| Produtos | Cadastro com SKU, NCM, CFOP, unidade, preço e alíquota de ICMS |
| Estoque | Entradas, saídas e ajustes de inventário com histórico; o saldo nunca fica negativo; alerta de estoque mínimo |
| Vendas | Baixa automática do estoque numa única transação; cancelamento devolve os itens |
| NF-e | Monta o XML no leiaute 4.00, calcula a chave de acesso de 44 dígitos e assina com certificado A1 |
| Agenda | Horários por profissional, sala ou equipamento, sem dupla reserva |
| Painel | Vendas e faturamento do dia, itens com estoque baixo e compromissos de hoje |
| Segurança | Chave de API por usuário, papéis admin e operador, auditoria de todas as ações |

## Arquitetura

```
 navegador (static/index.html)            integrações (ERP, e-commerce, scripts)
                 \                                     /
                  \──────── HTTPS + X-API-Key ────────/
                                   │
                         FastAPI  (app/main.py)
                    validação Pydantic · papéis · auditoria
          ┌──────────────┬──────────────┬──────────────┬──────────────┐
       stock.py       sales.py        nfe.py        signing.py      agenda.py
       saldo e        totais em       chave e XML   XMLDSig         conflito de
       histórico      centavos        leiaute 4.00  RSA-SHA1 / A1   horários
          └──────────────┴──────── SQLite (WAL, chaves estrangeiras) ┘
```

## Decisões de projeto

| Decisão | Motivo |
|---|---|
| Valores em centavos (inteiros) | Ponto flutuante erra arredondamento de dinheiro; centavos não |
| `CHECK (estoque >= 0)` no banco, além da regra no código | Mesmo um bug ou acesso direto ao banco não deixa o saldo negativo |
| Venda numa transação `BEGIN IMMEDIATE` | Se faltar estoque de um item, nada é gravado: nem venda, nem baixa |
| Consultas sempre parametrizadas | Elimina injeção de SQL |
| Chaves de API guardadas só como hash SHA-256 | Um vazamento do banco não entrega as chaves |
| Papéis com permissões explícitas | Operador vende e movimenta estoque; só admin cadastra produto, cancela venda e lê a auditoria |
| Assinatura implementada com lxml + cryptography | A SEFAZ exige C14N 1.0 com RSA-SHA1, perfil que bibliotecas genéricas recusam |
| Conflito de agenda por sobreposição de intervalo | `A.início < B.fim` e `A.fim > B.início`; horários que só se encostam são permitidos |
| Homologação por padrão (`tpAmb = 2`) | Nenhum documento sai com valor fiscal por engano |

## A chave de acesso

44 dígitos: `cUF (2) + AAMM (4) + CNPJ (14) + modelo 55 (2) + série (3) + número (9) + tpEmis (1) + código numérico (8) + DV (1)`.

O dígito verificador usa módulo 11: os 43 dígitos são multiplicados por pesos de 2 a 9, da direita para a esquerda, em ciclo. Se o resto da soma por 11 for 0 ou 1, o DV é 0; senão, é 11 menos o resto. Os testes conferem o cálculo com uma chave de exemplo publicada.

## A assinatura digital

1. O elemento `infNFe` é canonicalizado (C14N 1.0) e resumido com SHA-1.
2. O resumo vai para o `SignedInfo`, que também é canonicalizado e assinado com a chave privada do certificado A1 (RSA-SHA1).
3. O certificado X.509 é embutido em `KeyInfo`, para quem recebe conferir a assinatura.
4. `signing.verify()` refaz o processo: qualquer byte alterado no `infNFe` invalida a nota (há teste para isso).

## Rodando

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt -r requirements-dev.txt
python scripts/criar_admin.py "Seu Nome"               # mostra a chave de API uma única vez
uvicorn app.main:app --reload
```

Abra `http://127.0.0.1:8000`, cole a chave de API e use o painel. A documentação interativa da API fica em `/docs`.

Para assinar as notas em desenvolvimento:

```bash
python scripts/gerar_certificado_teste.py certificado_teste.pfx senha-de-teste
export GP_CERT_PATH=certificado_teste.pfx GP_CERT_PASSWORD=senha-de-teste
```

O certificado gerado é autoassinado e serve só para testes. Emissão real exige um certificado A1 ICP-Brasil emitido por autoridade certificadora credenciada.

## Configuração

| Variável | Uso |
|---|---|
| `GP_DB_PATH` | Caminho do banco SQLite |
| `GP_CERT_PATH`, `GP_CERT_PASSWORD` | Certificado A1 (.pfx) e senha |
| `GP_EMIT_*`, `GP_CUF`, `GP_SERIE` | Dados do emitente (CNPJ, IE, endereço, UF, série) |
| `GP_TP_AMB` | `2` homologação (padrão) ou `1` produção |

## Publicando com domínio próprio

1. Suba a aplicação num servidor (VPS ou container) atrás de um proxy reverso (Caddy ou Nginx) ouvindo só em `127.0.0.1:8000`.
2. No painel da Cloudflare, aponte o domínio: registro `A` (ou `CNAME`) para o servidor, com o proxy ativado.
3. Em SSL/TLS, use o modo **Full (strict)** com um certificado de origem no servidor. Ative "Always Use HTTPS" e HSTS.
4. Opcional: Cloudflare Access na frente do painel e regras de WAF limitando a API por país e taxa de requisições.

O certificado A1 e a senha ficam só no servidor, em variáveis de ambiente ou num cofre de segredos, nunca no repositório.

## Testes

```bash
pytest -q
```

Cobrem: dígito verificador e leiaute da chave, saldo que não fica negativo, venda atômica, totais e ICMS, cancelamento, assinatura que confere e detecta adulteração, conflitos de agenda, permissões por papel, bloqueio de entrada inválida e o fluxo completo pela API.

## Estrutura

```
app/
  main.py       rotas, autenticação e permissões
  schemas.py    validação de entrada
  db.py         esquema SQLite e transações
  security.py   chaves de API, papéis e auditoria
  stock.py      movimentos e alertas de estoque
  sales.py      vendas e cálculo de totais
  nfe.py        chave de acesso e XML da NF-e
  signing.py    assinatura XMLDSig e verificação
  agenda.py     agendamentos sem conflito
static/         painel web (HTML, CSS e JavaScript puros)
scripts/        certificado de teste e criação do admin
tests/          testes automatizados
```

## Roteiro

- [x] Estoque com histórico e saldo protegido
- [x] Vendas atômicas e cancelamento
- [x] XML da NF-e 4.00, chave de acesso e assinatura A1
- [x] Agenda sem dupla reserva e painel do dia
- [ ] Envio à SEFAZ (NFeAutorizacao4) com TLS mútuo e consulta de recibo
- [ ] Validação do XML contra os schemas XSD oficiais
- [ ] DANFE em PDF
- [ ] Cancelamento e carta de correção por evento
- [ ] Regras fiscais completas (Simples Nacional, ST, PIS/COFINS)
- [ ] PostgreSQL e autenticação por JWT com renovação

## Limitações conhecidas

- O cálculo de impostos é **simplificado**: aplica a alíquota de ICMS de cada produto. Não substitui o trabalho de um contador.
- O XML é gerado e assinado localmente, mas **não é transmitido à SEFAZ**. Sem a autorização, a nota não tem validade fiscal.
- O certificado de teste não é ICP-Brasil e é recusado por qualquer SEFAZ.
- SQLite atende bem um único servidor; para várias instâncias, o caminho é PostgreSQL.

## Licença

MIT
