# Docly

Plataforma para criar e publicar documentação de API, no estilo ReadMe, Mintlify e GitBook: guias em markdown, referência gerada a partir do OpenAPI, console **Try It**, versões, assistente de IA, servidor MCP, changelog com detecção de mudanças incompatíveis.

- **Backend:** Python 3.12, FastAPI, SQLAlchemy, Alembic (SQLite em desenvolvimento e PostgreSQL em produção)
- **Frontend:** Angular 22 (componentes standalone, signals, zoneless)

## Rodando localmente

Pré-requisitos: [uv](https://docs.astral.sh/uv/) e Node.js 22+.

```bash
./start.sh
```

| O quê | Endereço |
| --- | --- |
| Painel | http://localhost:4200 |
| Documentação de exemplo | http://localhost:4200/docs/nimbus-crm |
| API do backend (Swagger) | http://localhost:8000/api/docs |

Conta de demonstração: `demo@docly.dev` / `docly123`. Ela é criada na primeira execução, com o projeto "Nimbus CRM" em duas versões (1.0 e 2.0 beta).

Para ligar o assistente de IA localmente, exporte `ANTHROPIC_API_KEY` antes de rodar o `./start.sh`.

### Configuração local (`backend/.env`)

O backend lê `backend/.env` ao iniciar (variáveis já exportadas no terminal têm prioridade). Copie `backend/.env.example` para começar. Sem `DOCLY_DATABASE_URL`, o banco é um SQLite em `backend/data/`. Para usar um PostgreSQL local:

```bash
# backend/.env
DOCLY_DATABASE_URL=postgresql+psycopg://docly:docly@localhost:5432/docly
```

As tabelas são criadas sozinhas na primeira execução. Os testes sempre usam um SQLite temporário, mesmo com o `.env` apontando para o PostgreSQL.

Para rodar backend e frontend em terminais separados:

```bash
cd backend && uv run uvicorn app.main:app --port 8000 --reload
cd frontend && npx ng serve --port 4200
```

Testes:

```bash
cd backend && uv run pytest && uv run ruff check app tests
cd frontend && npx ng test --watch=false
```

## Funcionalidades

### Portal público (`/docs/:projeto`)
- Página inicial configurável, com busca, atalhos em cards e lista de seções
- Guias com sumário automático, callouts (`> [!NOTE]`, `[!TIP]`, `[!WARNING]`, `[!DANGER]`, além dos emojis do ReadMe) e abas de código
- Componentes de conteúdo: `:::steps`, `:::cards`, `:::tabs` e `:::accordion`
- Página de endpoint em duas abas: **Testar** (parâmetros preenchíveis com a explicação de cada um, corpo com campos aninhados e respostas com schema) e **Documentação** (o texto do endpoint). O **Try It** fica ao lado nas duas, com status, tempo, corpo e headers. A aba escolhida vale para todos os endpoints; links com âncora abrem na Documentação, e endpoints sem texto mostram só os campos
- **Ambientes** no Try It (URL base, ambientes do projeto e os que o leitor adicionar, como `http://localhost:8000`), cada um com a própria credencial. Endereços locais que o servidor não alcança são chamados direto do navegador
- **Copiar para o n8n**: o botão `n8n` copia um nó HTTP Request pronto (método, URL, query, headers e corpo). É só colar no canvas do n8n com Ctrl+V. Por padrão o nó usa uma credencial do n8n; também dá para levar a chave junto, ou copiar cURL, a URL com os parâmetros ou o corpo
- **Resposta em árvore**: clicar num campo copia a expressão do n8n para ele (ex.: `{{ $json.results[0].title }}`)
- **Requisições salvas e histórico** (botão "Requisições" ou ⌘J): salve os parâmetros de uma chamada, repita com um clique em qualquer ambiente, reabra no Try It ou exporte as salvas como coleção do Postman. Tudo fica só no navegador
- Exemplos de código gerados em 8 linguagens, ou escritos pela equipe para substituir o gerado
- **Versões** (`/docs/:projeto/v/2.0/...`) com seletor, marcação de beta e aviso de versão descontinuada
- Busca com ⌘K e atalho "Perguntar à IA" direto da busca
- **Perguntar à IA** (⌘I): respostas em streaming, baseadas só na documentação e com links para as páginas usadas
- Menu "Copiar página": copiar como Markdown, ver o `.md`, abrir no ChatGPT ou no Claude
- Aviso no topo, rodapé com links, CSS personalizado, tema claro e escuro, layout responsivo
- Barra lateral com largura ajustável (arraste a borda; clique duplo volta ao padrão) e nome completo de pastas e páginas ao passar o mouse
- "Esta página ajudou?" com comentário, além de navegação entre anterior e próxima

### Acesso
- Documentação pública não pede login. A página inicial do site mostra as documentações públicas (com uma só, abre direto nela); o painel fica em `/login`
- **Conta única de administrador**: quem entra com ela vê e edita tudo, inclusive projetos privados e páginas ocultas. Não há cadastro pelo site, equipe nem papéis: quem precisa editar usa essa conta
- **Páginas e pastas ocultas**: uma página (ou endpoint) oculta, ou uma pasta oculta pelo menu ⋮ dela, some para quem não está logado: menu, busca, link direto, Postman, OpenAPI, llms.txt, sitemap, assistente de IA, MCP e mock server. A pasta oculta leva junto as subpastas e as páginas, inclusive as criadas ou importadas depois; ao publicar a pasta, cada página volta como estava. Assim a mesma documentação serve à equipe (logada) e ao público. Logado, abra a documentação pelo "Ver documentação" do painel para ver tudo, com o oculto marcado
- A conta é criada (e a senha trocada) pela linha de comando: veja [Produção](#produção)

### Painel
- Árvore de páginas com arrastar e soltar, subpáginas e páginas ocultas (rascunho). A barra lateral tem largura ajustável (arraste a borda) e mostra o nome completo ao passar o mouse
- Editor markdown com prévia lado a lado, inserção de componentes, upload de imagem e ⌘S
- Editor de endpoint: método, caminho, parâmetros, corpo (por campos ou JSON Schema), respostas e exemplos de código
- **Histórico de revisões** por página, com autor, prévia e restauração
- Versões: criar do zero ou copiando outra versão, definir a padrão, marcar beta, descontinuar ou ocultar
- **Importação de OpenAPI 3, Swagger 2 e coleções do Postman** (JSON ou YAML) em três modos: sincronizar, só adicionar ou substituir, com **pré-visualização** antes de gravar. Pastas do Postman viram categorias, com as subpastas dentro delas (no painel, "Nova subcategoria" cria uma à mão). O texto de apresentação da coleção vira a página "Introdução" (enquanto ela tiver o texto padrão), e a descrição curta do projeto fica com o primeiro parágrafo. Exemplos salvos viram respostas documentadas (sem exemplo salvo, vale a resposta escrita na descrição, como "**Resposta** `200`" seguida de um bloco JSON) e `{{baseUrl}}` vira a URL base
- **Regras de exclusão**: rotas internas (`/v1/super-admin`, `POST /v1/service/token/`, `tag:Interno` ou `x-internal: true`) nunca entram na documentação, nem nos arquivos públicos. Endpoints ocultados à mão continuam ocultos depois de cada sincronização. Opcionalmente, endpoints novos entram ocultos para revisão
- **Sincronização pelo CI**: gere uma chave em "Importar e exportar" e envie a especificação a cada deploy (`POST /api/sync/:projeto` com `--data-binary @openapi.yaml`)
- Specs do drf-spectacular: operações sem `summary` ganham títulos legíveis ("Listar deals", "Ver deal"), tags enormes são divididas por recurso, e títulos renomeados no painel não são desfeitos pela sincronização
- **Detecção de mudanças incompatíveis** na sincronização (endpoint removido, novo parâmetro obrigatório, campo removido, tipo alterado…), com rascunho automático no changelog
- **Qualidade da documentação**: nota de 0 a 100 e lista do que corrigir (links quebrados, endpoint sem descrição, parâmetro de path não documentado, resposta sem exemplo…)
- **Analytics**: páginas mais vistas, buscas mais feitas, buscas sem resultado, perguntas à IA e comentários dos leitores
- Exportação para OpenAPI 3.1 (JSON ou YAML), coleção do Postman (arquivo ou link para "Import > Link") e ambientes do Postman com `baseUrl` e a variável da credencial

### Para IAs e integrações
- **Servidor MCP** por documentação em `/mcp/:projeto`, com as ferramentas `search_docs`, `get_page` e `list_pages`, para Claude, Cursor, VS Code e outros clientes MCP
- `llms.txt`, `llms-full.txt` e cada página em Markdown (`/api/public/projects/:projeto/:secao/:pagina/markdown`)
- `openapi.json`, `openapi.yaml`, `postman.json`, `sitemap.xml` e `robots.txt`
- **Mock server**: `/api/mock/:projeto/...` responde com os exemplos documentados, para o Try It funcionar antes de a API existir

## Produção

### Com Docker Compose (PostgreSQL + backend + nginx)

```bash
cp .env.example .env     # preencha POSTGRES_PASSWORD, DOCLY_SECRET_KEY e as URLs públicas
docker compose up -d --build
```

O site fica em `http://localhost:8080`. Coloque na frente um proxy com HTTPS, como Caddy, Traefik ou o balanceador do seu provedor.

Com um nginx no próprio servidor (e o Cloudflare na frente, se for o caso), use [`deploy/nginx-host.conf.example`](deploy/nginx-host.conf.example): ele traz o bloco HTTPS com Let's Encrypt, o IP real do visitante vindo do Cloudflare, o limite de upload e o streaming da IA. No `.env`, publique o container só para o nginx com `DOCLY_PORT=127.0.0.1:8081`.

Crie a conta de administrador pela linha de comando (a senha é pedida no terminal):

```bash
docker compose exec backend python -m app.manage criar-admin voce@empresa.com "Seu Nome"
```

O mesmo comando, rodado de novo para o mesmo e-mail, troca a senha (não há "esqueci a senha" por e-mail). Localmente: `cd backend && uv run python -m app.manage criar-admin ...`.

O que vem configurado:

- As migrações do banco (Alembic) rodam sozinhas quando o backend inicia
- O nginx serve o Angular com cache longo para arquivos com hash, gzip, Content-Security-Policy rígida e repasse de `/api`, `/uploads` e `/mcp` ao backend (com streaming para a IA)
- O backend roda como usuário sem privilégios (código só leitura), com healthcheck em `/api/ready`
- O nginx só sobe depois que o backend está saudável e reinicia quando o backend é recriado num deploy
- O nginx repassa ao backend o IP real do cliente: o `X-Forwarded-For` só é aceito quando vem de um IP de rede interna (o proxy HTTPS na frente), então ninguém escapa do rate limit forjando o próprio IP
- Logs de todos os serviços com rotação (5 arquivos de 10 MB por serviço)
- Uploads e banco ficam em volumes persistentes

### Checklist antes de abrir para o público
- [ ] `DOCLY_SECRET_KEY` com 32 ou mais caracteres aleatórios. Sem ela, o backend não sobe em produção.
- [ ] `DOCLY_PUBLIC_APP_URL` e `DOCLY_CORS_ORIGINS` apontando para o domínio final
- [ ] HTTPS no proxy da frente
- [ ] Conta de administrador criada com `python -m app.manage criar-admin`, com uma senha forte
- [ ] Backup do volume do PostgreSQL (`pgdata`) e do volume de uploads

### Variáveis de ambiente do backend

| Variável | Padrão | Uso |
| --- | --- | --- |
| `DOCLY_ENV` | `development` | `production` liga os padrões seguros abaixo |
| `DOCLY_DATABASE_URL` | SQLite em `backend/data/` | Ex.: `postgresql+psycopg://user:senha@host:5432/docly` |
| `DOCLY_SECRET_KEY` | gerada em `data/.secret_key` (só em dev) | Assinatura das sessões. Obrigatória em produção |
| `DOCLY_PUBLIC_APP_URL` | `http://localhost:4200` | Endereço público, usado no sitemap, no llms.txt e no MCP |
| `DOCLY_CORS_ORIGINS` | igual a `DOCLY_PUBLIC_APP_URL` | Origens permitidas, separadas por vírgula |
| `DOCLY_TRUST_PROXY` | `true` em produção | Usa `X-Forwarded-For` para identificar o IP no rate limit |
| `DOCLY_TRYIT_BLOCK_PRIVATE` | `true` em produção | Bloqueia o Try It para IPs privados e localhost (proteção contra SSRF) |
| `DOCLY_SEED_DEMO` | `true` só em dev | Cria a conta e o projeto de demonstração |
| `DOCLY_ENABLE_API_DOCS` | `true` só em dev | Expõe o Swagger do backend em `/api/docs` |
| `DOCLY_AUTO_MIGRATE` | `true` | Roda `alembic upgrade head` ao iniciar |
| `DOCLY_RATE_AUTH` / `_TRYIT` / `_SEARCH` / `_ASK` / `_PUBLIC_WRITE` / `_UPLOAD` | 10 / 60 / 120 / 10 / 20 / 30 | Requisições por minuto por IP |
| `ANTHROPIC_API_KEY` | (vazio) | Liga o assistente de IA |
| `DOCLY_AI_MODEL` | `claude-opus-5-5` | Modelo usado pelo assistente |
| `DOCLY_AI_EFFORT` | `low` | Esforço de raciocínio (`low`, `medium`, `high`…). Mais alto responde melhor, mas fica mais lento e mais caro |
| `DOCLY_LOG_JSON` | `true` em produção | Logs estruturados em JSON, com `request_id` |

### Assistente de IA
- Usa a API do Claude (SDK oficial `anthropic`) com resposta em streaming
- A documentação inteira vai no contexto com **prompt caching**, então perguntas seguidas sobre a mesma documentação reaproveitam o cache e saem mais baratas. Documentações muito grandes passam a usar só as páginas mais relevantes.
- Usa o **fallback** do servidor da Anthropic (`fallbacks: "default"`): se o modelo recusar a pergunta por um filtro de segurança, a API tenta o modelo recomendado automaticamente
- O limite padrão é de 10 perguntas por minuto por IP

### Sincronização pelo CI

Em "Importar e exportar", gere a chave de sincronização e guarde como segredo do repositório da API (ex.: `DOCLY_SYNC_KEY`). No pipeline:

```bash
python manage.py spectacular --file openapi.yaml   # ou o gerador da sua API
curl -fsS -X POST "https://docs.suaempresa.com/api/sync/meu-projeto" \
  -H "Authorization: Bearer $DOCLY_SYNC_KEY" \
  --data-binary @openapi.yaml
```

Valem as regras de exclusão do projeto. Use `?dry_run=true` para só ver o que mudaria, `?version=2.0` para outra versão e `?changelog=false` para não criar o rascunho.

### Limitações conhecidas
- O Content-Security-Policy do nginx libera chamadas do navegador só para `localhost` e `127.0.0.1`. Ambientes em IPs de rede interna precisam que o servidor do Docly os alcance (`DOCLY_TRYIT_BLOCK_PRIVATE=false`) ou um ajuste no `connect-src`.
- O rate limit fica em memória, por processo. Com várias réplicas do backend, troque por um backend compartilhado como o Redis.
- O portal é uma SPA. O Google indexa páginas renderizadas em JavaScript e há sitemap, mas renderização no servidor (SSR) melhoraria o SEO.
- Não há envio de e-mail: senha esquecida se troca pela linha de comando.
- Trocar a senha não encerra sessões já abertas (o login vale por 7 dias). Para derrubar todas as sessões, troque o `DOCLY_SECRET_KEY` e reinicie o backend.

## Estrutura

```
backend/
  app/
    main.py              # app FastAPI, middlewares, migrações, health
    config.py            # variáveis de ambiente
    middleware.py        # logs, request id, headers de segurança, rate limit
    models.py            # usuários, projetos, versões, páginas, revisões, buscas…
    manage.py            # linha de comando: criar-admin
    routers/             # auth, projects, content, public (inclui MCP e IA), tryit (proxy + mock), sync
    services/            # openapi (import/diff/export/Postman), ai, mcp, quality, corpus, versions, seed
  migrations/            # Alembic
  tests/
frontend/
  src/app/core/          # API, auth, modelos, tema, toasts
  src/app/shared/        # markdown e componentes, snippets, ícones
  src/app/features/docs/ # portal público, Try It, busca, assistente de IA
  src/app/features/admin/# painel do projeto, editores, configurações
  nginx.conf             # servidor de produção
docker-compose.yml
deploy/nginx-host.conf.example # nginx do servidor com HTTPS (e Cloudflare) na frente do Docly
.github/workflows/ci.yml # testes, lint, build e imagens Docker
```

## Próximos passos sugeridos
- Sincronização bidirecional com GitHub (cada edição vira um PR) e revisão de alterações antes de publicar
- Chave de API do leitor preenchida automaticamente no Try It
- Domínio próprio por projeto e renderização no servidor
- Tradução automática com IA e documentação em vários idiomas
- Agente de IA que sugere atualizações a partir das buscas sem resultado e das perguntas não respondidas

## Segurança

Encontrou uma vulnerabilidade? Veja [SECURITY.md](SECURITY.md) para reportar em privado.

## Licença

[MIT](LICENSE)
