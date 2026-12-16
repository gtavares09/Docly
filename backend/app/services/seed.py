"""Dados de demonstração: usuário, projeto "Nimbus CRM" com guias, endpoints e changelog."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import PUBLIC_API_URL
from ..models import Category, ChangelogEntry, Page, Project, User
from ..security import hash_password
from ..utils import slugify
from .openapi import import_spec
from .versions import create_version, fork_version

DEMO_EMAIL = "demo@docly.dev"
DEMO_PASSWORD = "docly123"
DEMO_SLUG = "nimbus-crm"


def _customer(id_: int = 1842, name: str = "Mercado Boa Vista Ltda") -> dict:
    return {
        "id": id_,
        "name": name,
        "document": "12.345.678/0001-90",
        "email": "financeiro@mercadoboavista.example",
        "phone": "+55 11 98888-7766",
        "segment": "varejo",
        "owner_id": 17,
        "created_at": "2026-03-14T10:22:31-03:00",
        "updated_at": "2026-11-02T16:05:12-03:00",
    }


def _deal(id_: int = 9051) -> dict:
    return {
        "id": id_,
        "title": "Renovação anual — Mercado Boa Vista",
        "value": 48900.0,
        "currency": "BRL",
        "status": "open",
        "stage_id": 3,
        "customer_id": 1842,
        "expected_close_date": "2026-12-15",
        "created_at": "2026-10-01T09:00:00-03:00",
    }


CUSTOMER_SCHEMA = {
    "type": "object",
    "properties": {
        "id": {"type": "integer", "description": "Identificador único do cliente."},
        "name": {"type": "string", "description": "Razão social ou nome completo."},
        "document": {"type": "string", "description": "CPF ou CNPJ formatado."},
        "email": {"type": "string", "format": "email"},
        "phone": {"type": "string"},
        "segment": {"type": "string", "enum": ["varejo", "industria", "servicos", "saude", "educacao"]},
        "owner_id": {"type": "integer", "description": "Usuário responsável pela conta."},
        "created_at": {"type": "string", "format": "date-time"},
        "updated_at": {"type": "string", "format": "date-time"},
    },
}

ERROR_401 = {"401": {"description": "Token ausente ou inválido", "content": {"application/json": {"example": {"success": False, "message": "Unauthenticated."}}}}}
ERROR_404 = {"404": {"description": "Recurso não encontrado", "content": {"application/json": {"example": {"success": False, "message": "Not Found"}}}}}
ERROR_422 = {"422": {"description": "Erro de validação", "content": {"application/json": {"example": {"success": False, "message": "Os dados enviados são inválidos.", "errors": {"email": ["O campo email deve ser um endereço válido."]}}}}}}

ID_PARAM = {"name": "id", "in": "path", "required": True, "description": "ID do recurso.", "schema": {"type": "integer", "example": 1842}}
PAGINATION = [
    {"name": "page", "in": "query", "description": "Página de resultados (começa em 1).", "schema": {"type": "integer", "default": 1}},
    {"name": "per_page", "in": "query", "description": "Itens por página. Máximo de 100.", "schema": {"type": "integer", "default": 25, "maximum": 100}},
]

DEMO_SPEC = {
    "openapi": "3.1.0",
    "info": {"title": "Nimbus CRM API", "version": "1.0.0"},
    "servers": [{"url": f"{PUBLIC_API_URL}/api/mock/{DEMO_SLUG}/v1"}],
    "components": {
        "securitySchemes": {"token": {"type": "apiKey", "in": "header", "name": "token"}},
        "schemas": {"Customer": CUSTOMER_SCHEMA},
    },
    "tags": [{"name": "Clientes"}, {"name": "Negócios"}, {"name": "Webhooks"}],
    "paths": {
        "/me": {
            "get": {
                "tags": ["Clientes"],
                "operationId": "validar-token",
                "summary": "Validar token",
                "description": "Retorna os dados do usuário dono do token. Use este endpoint para confirmar que sua credencial está funcionando antes de integrar o restante da API.",
                "responses": {
                    "200": {"description": "Token válido", "content": {"application/json": {"example": {"success": True, "data": {"id": 17, "name": "Ana Souza", "email": "ana@nimbus.dev", "account": "Nimbus Demo"}}}}},
                    **ERROR_401,
                },
            }
        },
        "/customers": {
            "get": {
                "tags": ["Clientes"],
                "operationId": "listar-clientes",
                "summary": "Listar clientes",
                "description": "Lista os clientes da conta, do mais recente para o mais antigo. Combine os filtros abaixo para refinar a busca.",
                "parameters": PAGINATION + [
                    {"name": "search", "in": "query", "description": "Busca por nome, e-mail ou documento.", "schema": {"type": "string"}},
                    {"name": "segment", "in": "query", "description": "Filtra pelo segmento do cliente.", "schema": {"type": "string", "enum": ["varejo", "industria", "servicos", "saude", "educacao"]}},
                    {"name": "created_from", "in": "query", "description": "Data inicial de criação (AAAA-MM-DD).", "schema": {"type": "string", "format": "date"}},
                ],
                "responses": {
                    "200": {"description": "Lista paginada de clientes", "content": {"application/json": {"example": {"success": True, "data": [_customer(), _customer(1843, "Clínica Sorriso Pleno")], "meta": {"page": 1, "per_page": 25, "total": 2}}}}},
                    **ERROR_401,
                },
            },
            "post": {
                "tags": ["Clientes"],
                "operationId": "criar-cliente",
                "summary": "Criar cliente",
                "description": "Cria um novo cliente. O campo `document` é validado (CPF ou CNPJ) e precisa ser único na conta.",
                "requestBody": {
                    "required": True,
                    "content": {"application/json": {"schema": {
                        "type": "object",
                        "required": ["name", "document"],
                        "properties": {
                            "name": {"type": "string", "description": "Razão social ou nome completo.", "example": "Mercado Boa Vista Ltda"},
                            "document": {"type": "string", "description": "CPF ou CNPJ, com ou sem máscara.", "example": "12.345.678/0001-90"},
                            "email": {"type": "string", "format": "email", "description": "E-mail principal de contato."},
                            "phone": {"type": "string", "description": "Telefone no formato internacional."},
                            "segment": {"type": "string", "enum": ["varejo", "industria", "servicos", "saude", "educacao"], "description": "Segmento de atuação."},
                            "owner_id": {"type": "integer", "description": "ID do usuário responsável. Padrão: dono do token."},
                            "address": {
                                "type": "object",
                                "description": "Endereço comercial.",
                                "properties": {
                                    "street": {"type": "string"},
                                    "city": {"type": "string"},
                                    "state": {"type": "string", "description": "UF com 2 letras."},
                                    "zip": {"type": "string", "description": "CEP."},
                                },
                            },
                        },
                    }}},
                },
                "responses": {
                    "201": {"description": "Cliente criado", "content": {"application/json": {"example": {"success": True, "data": _customer()}}}},
                    **ERROR_401,
                    **ERROR_422,
                },
            },
        },
        "/customers/{id}": {
            "parameters": [ID_PARAM],
            "get": {
                "tags": ["Clientes"],
                "operationId": "ver-cliente",
                "summary": "Ver detalhes do cliente",
                "parameters": [{"name": "with", "in": "query", "description": "Relações para incluir na resposta, separadas por vírgula: `deals`, `contacts`, `owner`.", "schema": {"type": "string"}}],
                "responses": {"200": {"description": "Cliente encontrado", "content": {"application/json": {"example": {"success": True, "data": _customer()}}}}, **ERROR_404},
            },
            "patch": {
                "tags": ["Clientes"],
                "operationId": "atualizar-cliente",
                "summary": "Atualizar cliente",
                "description": "Atualiza somente os campos enviados.",
                "requestBody": {"content": {"application/json": {"schema": {"type": "object", "properties": {
                    "name": {"type": "string"}, "email": {"type": "string", "format": "email"}, "phone": {"type": "string"},
                    "segment": {"type": "string", "enum": ["varejo", "industria", "servicos", "saude", "educacao"]},
                }}}}},
                "responses": {"200": {"description": "Cliente atualizado", "content": {"application/json": {"example": {"success": True, "data": _customer()}}}}, **ERROR_404, **ERROR_422},
            },
            "delete": {
                "tags": ["Clientes"],
                "operationId": "remover-cliente",
                "summary": "Remover cliente",
                "description": "Remove o cliente e arquiva os negócios vinculados. Esta ação não pode ser desfeita.",
                "responses": {"200": {"description": "Cliente removido", "content": {"application/json": {"example": {"success": True, "message": "Cliente removido."}}}}, **ERROR_404},
            },
        },
        "/deals": {
            "get": {
                "tags": ["Negócios"],
                "operationId": "listar-negocios",
                "summary": "Listar negócios",
                "parameters": PAGINATION + [
                    {"name": "status", "in": "query", "description": "Situação do negócio.", "schema": {"type": "string", "enum": ["open", "won", "lost"]}},
                    {"name": "stage_id", "in": "query", "description": "Filtra por etapa do funil.", "schema": {"type": "integer"}},
                    {"name": "value_min", "in": "query", "description": "Valor mínimo, em reais.", "schema": {"type": "number"}},
                ],
                "responses": {"200": {"description": "Lista de negócios", "content": {"application/json": {"example": {"success": True, "data": [_deal()], "meta": {"page": 1, "per_page": 25, "total": 1}}}}}, **ERROR_401},
            },
            "post": {
                "tags": ["Negócios"],
                "operationId": "criar-negocio",
                "summary": "Criar negócio",
                "requestBody": {"required": True, "content": {"application/json": {"schema": {
                    "type": "object",
                    "required": ["title", "customer_id", "stage_id"],
                    "properties": {
                        "title": {"type": "string", "description": "Nome do negócio.", "example": "Renovação anual"},
                        "customer_id": {"type": "integer", "description": "Cliente vinculado.", "example": 1842},
                        "stage_id": {"type": "integer", "description": "Etapa inicial do funil.", "example": 1},
                        "value": {"type": "number", "description": "Valor estimado em reais.", "example": 48900},
                        "expected_close_date": {"type": "string", "format": "date", "description": "Previsão de fechamento."},
                        "tags": {"type": "array", "items": {"type": "string"}, "description": "Etiquetas livres."},
                    },
                }}}},
                "responses": {"201": {"description": "Negócio criado", "content": {"application/json": {"example": {"success": True, "data": _deal()}}}}, **ERROR_422},
            },
        },
        "/deals/{id}/stage": {
            "put": {
                "tags": ["Negócios"],
                "operationId": "mover-negocio-de-etapa",
                "summary": "Mover negócio de etapa",
                "description": "Move o negócio para outra etapa do funil e registra o histórico de movimentação.",
                "parameters": [ID_PARAM],
                "requestBody": {"required": True, "content": {"application/json": {"schema": {"type": "object", "required": ["stage_id"], "properties": {
                    "stage_id": {"type": "integer", "description": "Etapa de destino.", "example": 4},
                    "reason": {"type": "string", "description": "Motivo da movimentação (opcional)."},
                }}}}},
                "responses": {"200": {"description": "Negócio movido", "content": {"application/json": {"example": {"success": True, "data": {**_deal(), "stage_id": 4}}}}}, **ERROR_404},
            }
        },
        "/webhooks": {
            "post": {
                "tags": ["Webhooks"],
                "operationId": "criar-webhook",
                "summary": "Criar webhook",
                "description": "Registra uma URL para receber eventos em tempo real. Enviamos um `POST` com o payload do evento e o header `X-Nimbus-Signature` para validação.",
                "requestBody": {"required": True, "content": {"application/json": {"schema": {"type": "object", "required": ["url", "events"], "properties": {
                    "url": {"type": "string", "format": "uri", "description": "Endereço HTTPS que receberá os eventos.", "example": "https://minhaempresa.com/webhooks/nimbus"},
                    "events": {"type": "array", "items": {"type": "string", "enum": ["customer.created", "deal.won", "deal.lost", "deal.stage_changed"]}, "description": "Eventos assinados.", "example": ["deal.won"]},
                    "secret": {"type": "string", "description": "Segredo usado para assinar o payload."},
                }}}}},
                "responses": {"201": {"description": "Webhook criado", "content": {"application/json": {"example": {"success": True, "data": {"id": "wh_8f2a91", "url": "https://minhaempresa.com/webhooks/nimbus", "events": ["deal.won"], "active": True}}}}}},
            }
        },
    },
}

QUICKSTART = """Siga os passos abaixo para sair do zero até a primeira integração funcionando.

:::steps
### Gere seu token
Acesse **Configurações → Integrações → API** no Nimbus e clique em **Gerar token**. Guarde o valor em um cofre de segredos.

### Valide a credencial
Faça uma chamada para [Validar token](/reference/validar-token). Se a resposta for `200`, está tudo certo.

```bash
curl https://api.nimbus.dev/v1/me -H "token: SEU_TOKEN"
```

### Crie seu primeiro cliente
Use [Criar cliente](/reference/criar-cliente) com `name` e `document`. O retorno traz o `id` que você vai usar nos negócios.

### Receba eventos em tempo real
Registre um [webhook](/reference/criar-webhook) para saber quando um negócio for ganho ou perdido.
:::

## SDKs oficiais

:::tabs
@tab Node.js
```bash
npm install @nimbus/sdk
```
```javascript
import { Nimbus } from '@nimbus/sdk';
const nimbus = new Nimbus({ token: process.env.NIMBUS_TOKEN });
const clientes = await nimbus.customers.list({ per_page: 50 });
```
@tab Python
```bash
pip install nimbus-sdk
```
```python
from nimbus import Nimbus

nimbus = Nimbus(token=os.environ["NIMBUS_TOKEN"])
clientes = nimbus.customers.list(per_page=50)
```
@tab PHP
```bash
composer require nimbus/sdk
```
:::

## Perguntas frequentes

:::accordion Existe ambiente de testes (sandbox)?
Sim. Crie uma conta de testes em **Configurações → Ambientes**. Os dados são apagados a cada 30 dias.
:::

:::accordion Os IDs mudam entre ambientes?
Mudam. Nunca reutilize IDs do sandbox em produção.
:::
"""

LANDING = """:::cards
- [Começar agora](/guides/guia-rapido) Do token à primeira chamada em 5 minutos.
- [Autenticação](/guides/autenticacao) Como gerar e enviar seu token.
- [Referência da API](/reference/listar-clientes) Todos os endpoints com console para testar.
- [Webhooks](/reference/criar-webhook) Receba eventos em tempo real.
:::

## Novidades

Confira o [changelog](/changelog) para ver o que mudou recentemente na API.
"""

GUIDES = [
    ("Começando", [
        ("Guia rápido", "Do zero à primeira integração em quatro passos.", QUICKSTART),
        ("Introdução", "Tudo o que você precisa para fazer sua primeira chamada.", """A API do **Nimbus CRM** permite integrar clientes, negócios e automações do seu CRM com qualquer sistema. Ela segue o padrão REST, recebe e devolve JSON e usa códigos HTTP convencionais.

## URL base

Todas as requisições são feitas para:

```
https://api.nimbus.dev/v1
```

> [!NOTE] Ambiente de demonstração
> Nesta documentação a URL base aponta para o **mock server** do Docly, que responde com os exemplos documentados. Use o botão **Try It** de qualquer endpoint para testar.

## Primeiros passos

1. Gere um token em **Configurações → Integrações → API**.
2. Envie o token no header `token` em todas as requisições.
3. Faça uma chamada para [Validar token](/reference/validar-token) e confira a resposta.

## Exemplo rápido

```bash cURL
curl https://api.nimbus.dev/v1/me \\
  -H "token: SEU_TOKEN" \\
  -H "Accept: application/json"
```
```javascript Node.js
const res = await fetch('https://api.nimbus.dev/v1/me', {
  headers: { token: process.env.NIMBUS_TOKEN, Accept: 'application/json' },
});
console.log(await res.json());
```
```python Python
import os, requests

res = requests.get(
    "https://api.nimbus.dev/v1/me",
    headers={"token": os.environ["NIMBUS_TOKEN"], "Accept": "application/json"},
)
print(res.json())
```
"""),
        ("Autenticação", "Como gerar e enviar seu token de acesso.", """Toda requisição precisa de um **token de API** enviado no header `token`.

```http
GET /v1/customers HTTP/1.1
Host: api.nimbus.dev
token: SEU_TOKEN
Accept: application/json
```

## Gerando o token

O token é pessoal e herda as permissões do usuário que o gerou. Recomendamos criar um usuário dedicado à integração, com acesso somente ao que for necessário.

> [!WARNING] Guarde o token com segurança
> Nunca exponha o token em código que roda no navegador ou em repositórios públicos. Se suspeitar de vazamento, gere um novo token — o anterior é revogado na hora.

## Erros de autenticação

| Status | Significado | O que fazer |
| --- | --- | --- |
| `401` | Token ausente ou inválido | Confira o header `token` |
| `403` | Token sem permissão | Ajuste as permissões do usuário |
| `429` | Limite de requisições excedido | Aguarde e tente novamente |
"""),
        ("Limites de requisição", "Quantas chamadas você pode fazer por minuto.", """Cada token pode fazer até **120 requisições por minuto**. Os headers abaixo acompanham toda resposta:

| Header | Descrição |
| --- | --- |
| `X-RateLimit-Limit` | Limite total da janela |
| `X-RateLimit-Remaining` | Requisições restantes |
| `Retry-After` | Segundos até liberar (apenas em `429`) |

> [!TIP] Boa prática
> Ao receber `429`, espere o tempo indicado em `Retry-After` e aplique *backoff* exponencial nas próximas tentativas.
"""),
    ]),
    ("Conceitos", [
        ("Paginação", "Como navegar por listas grandes.", """Endpoints de listagem são paginados. Use `page` e `per_page` (máximo 100):

```bash
curl "https://api.nimbus.dev/v1/customers?page=2&per_page=50" -H "token: SEU_TOKEN"
```

A resposta inclui o objeto `meta`:

```json
{
  "data": [],
  "meta": { "page": 2, "per_page": 50, "total": 312 }
}
```
"""),
        ("Erros", "Formato padrão das respostas de erro.", """Erros seguem sempre o mesmo formato, com `success: false` e uma mensagem legível:

```json
{
  "success": false,
  "message": "Os dados enviados são inválidos.",
  "errors": { "email": ["O campo email deve ser um endereço válido."] }
}
```

> [!DANGER] Não faça retry em erros 4xx
> Erros `400`, `404` e `422` indicam problema na requisição. Repetir sem corrigir os dados só consome seu limite.
"""),
    ]),
]

CHANGELOG = [
    ("Webhooks de mudança de etapa", "added", "Agora é possível assinar o evento `deal.stage_changed` e ser notificado sempre que um negócio mudar de etapa no funil.", 3),
    ("Busca de clientes mais rápida", "improved", "O filtro `search` em [Listar clientes](/reference/listar-clientes) passou a usar um índice dedicado e responde até 4x mais rápido em contas grandes.", 12),
    ("Paginação por cursor descontinuada", "deprecated", "O parâmetro `cursor` será removido em 01/03/2027. Migre para `page` e `per_page`.", 30),
]


def seed_demo(db: Session) -> None:
    if db.scalar(select(User).where(User.email == DEMO_EMAIL)):
        return
    user = User(name="Usuário Demo", email=DEMO_EMAIL, password_hash=hash_password(DEMO_PASSWORD))
    db.add(user)
    db.flush()
    project = Project(
        owner=user,
        name="Nimbus CRM",
        slug=DEMO_SLUG,
        description="API REST para integrar clientes, negócios e automações do Nimbus CRM.",
        primary_color="#2F5BEA",
        landing_enabled=True,
        landing_content=LANDING,
        support_url="mailto:suporte@nimbus.dev",
        announcement="Novo: webhooks de mudança de etapa já estão disponíveis.",
        announcement_link="/changelog",
        footer_links=[{"label": "Status da API", "url": "https://status.nimbus.dev"}, {"label": "Termos de uso", "url": "https://nimbus.dev/termos"}],
    )
    db.add(project)
    db.flush()
    v1 = create_version(db, project, "1.0", is_default=True)

    for c_order, (cat_title, pages) in enumerate(GUIDES):
        cat = Category(project=project, version=v1, section="guides", title=cat_title, slug=slugify(cat_title), order=c_order)
        db.add(cat)
        db.flush()
        for p_order, (title, excerpt, content) in enumerate(pages):
            db.add(Page(project=project, version_id=v1.id, category=cat, section="guides", kind="doc", title=title, slug=slugify(title), excerpt=excerpt, content=content, order=p_order))
    db.flush()

    import_spec(db, project, DEMO_SPEC, v1, mode="merge")
    db.flush()

    # Versão 2.0 em beta, copiada da 1.0, para demonstrar o seletor de versões.
    v2 = create_version(db, project, "2.0", is_beta=True)
    db.refresh(project)
    fork_version(db, project, v1, v2)

    now = datetime.now(timezone.utc)
    for title, typ, content, days_ago in CHANGELOG:
        when = now - timedelta(days=days_ago)
        db.add(ChangelogEntry(project=project, title=title, type=typ, content=content, created_at=when, updated_at=when))
    db.commit()
