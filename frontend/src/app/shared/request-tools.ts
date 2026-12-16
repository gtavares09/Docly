/** Ferramentas do dia a dia em cima de uma requisição: nó do n8n, ambiente do Postman e caminhos de JSON. */
import { AuthType, HttpMethod } from '../core/models';
import { SnippetRequest, fullUrl } from './snippets';

export interface AuthInfo {
  type: AuthType;
  /** Nome do header ou do parâmetro de query da chave (apiKey). */
  name: string;
  in: 'header' | 'query';
}

/**
 * credential: o nó usa uma credencial do n8n (a chave fica guardada no n8n, não no workflow).
 * inline: a chave vai junto no header ou na query (prático para testar; evite em workflows compartilhados).
 */
export type N8nAuthMode = 'credential' | 'inline';

const N8N_CREDENTIAL: Record<Exclude<AuthType, 'none'>, (a: AuthInfo) => string> = {
  apiKey: (a) => (a.in === 'query' ? 'httpQueryAuth' : 'httpHeaderAuth'),
  bearer: () => 'httpHeaderAuth',
  basic: () => 'httpBasicAuth',
};

/** Headers que o n8n define sozinho a partir das opções do nó. */
const N8N_SKIP_HEADERS = new Set(['accept', 'content-type', 'content-length', 'host']);

export function isAuthPart(auth: AuthInfo, kind: 'header' | 'query', name: string, value: string): boolean {
  const lower = name.toLowerCase();
  if (auth.type === 'apiKey') return auth.in === kind && lower === auth.name.toLowerCase();
  if (kind !== 'header' || lower !== 'authorization') return false;
  if (auth.type === 'bearer') return /^bearer\s/i.test(value);
  return auth.type === 'basic' && /^basic\s/i.test(value);
}

function uuid(): string {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) return crypto.randomUUID();
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    return (c === 'x' ? r : (r & 0x3) | 0x8).toString(16);
  });
}

/**
 * Workflow do n8n com um nó HTTP Request já configurado.
 * Cole no canvas do n8n com Ctrl+V (Cmd+V) e o nó aparece pronto.
 */
export function toN8nWorkflow(req: SnippetRequest, opts: { name: string; auth: AuthInfo; mode: N8nAuthMode }): string {
  const { auth, mode } = opts;
  const useCredential = mode === 'credential' && auth.type !== 'none';
  const keep = (kind: 'header' | 'query') => ([k, v]: [string, string]) => !(useCredential && isAuthPart(auth, kind, k, v));
  const query = req.query.filter(keep('query'));
  const headers = req.headers.filter(keep('header')).filter(([k]) => !N8N_SKIP_HEADERS.has(k.toLowerCase()));

  const params: Record<string, unknown> = {};
  if (req.method.toLowerCase() !== 'get') params['method'] = req.method.toUpperCase();
  params['url'] = req.url;
  if (useCredential) {
    params['authentication'] = 'genericCredentialType';
    params['genericAuthType'] = N8N_CREDENTIAL[auth.type as Exclude<AuthType, 'none'>](auth);
  }
  if (query.length) {
    params['sendQuery'] = true;
    params['queryParameters'] = { parameters: query.map(([name, value]) => ({ name, value })) };
  }
  if (headers.length) {
    params['sendHeaders'] = true;
    params['headerParameters'] = { parameters: headers.map(([name, value]) => ({ name, value })) };
  }
  if (req.body !== null && req.body !== '') {
    params['sendBody'] = true;
    const ct = (req.contentType || 'application/json').toLowerCase();
    if (ct.includes('json')) {
      params['specifyBody'] = 'json';
      let json = req.body;
      try {
        json = JSON.stringify(JSON.parse(req.body), null, 2);
      } catch {
        /* mantém como veio */
      }
      params['jsonBody'] = json;
    } else if (ct.includes('x-www-form-urlencoded')) {
      params['contentType'] = 'form-urlencoded';
      params['bodyParameters'] = { parameters: [...new URLSearchParams(req.body)].map(([name, value]) => ({ name, value })) };
    } else {
      params['contentType'] = 'raw';
      params['rawContentType'] = req.contentType;
      params['body'] = req.body;
    }
  }
  params['options'] = {};

  const node = {
    parameters: params,
    type: 'n8n-nodes-base.httpRequest',
    typeVersion: 4.2,
    position: [0, 0],
    id: uuid(),
    name: opts.name.slice(0, 120) || 'HTTP Request',
  };
  return JSON.stringify({ nodes: [node], connections: {}, pinData: {} }, null, 2);
}

/** Nome da credencial que o n8n vai pedir, para mostrar na dica depois de copiar. */
export function n8nCredentialLabel(auth: AuthInfo): string {
  switch (auth.type) {
    case 'apiKey':
      return auth.in === 'query' ? `Query Auth (parâmetro ${auth.name})` : `Header Auth (header ${auth.name})`;
    case 'bearer':
      return 'Header Auth (Authorization: Bearer …)';
    case 'basic':
      return 'Basic Auth';
    default:
      return '';
  }
}

// ---------------------------------------------------------------- Postman
/** Variáveis que a coleção exportada pelo Docly usa ({{baseUrl}}, {{apiKey}}, {{token}}…). */
export function postmanEnvironment(opts: { name: string; baseUrl: string; auth: AuthInfo; credential?: string; user?: string }): string {
  const values: { key: string; value: string; type: 'default' | 'secret'; enabled: boolean }[] = [
    { key: 'baseUrl', value: opts.baseUrl, type: 'default', enabled: true },
  ];
  const cred = opts.credential ?? '';
  if (opts.auth.type === 'apiKey') values.push({ key: 'apiKey', value: cred, type: 'secret', enabled: true });
  if (opts.auth.type === 'bearer') values.push({ key: 'token', value: cred, type: 'secret', enabled: true });
  if (opts.auth.type === 'basic') {
    values.push({ key: 'username', value: opts.user ?? '', type: 'default', enabled: true });
    values.push({ key: 'password', value: cred, type: 'secret', enabled: true });
  }
  return JSON.stringify({ id: uuid(), name: opts.name, values, _postman_variable_scope: 'environment' }, null, 2);
}

export interface PostmanItem {
  name: string;
  method: HttpMethod;
  /** Caminho já com os valores (sem a URL base). */
  path: string;
  query: [string, string][];
  headers: [string, string][];
  body: string | null;
  contentType: string | null;
}

/** Coleção do Postman com requisições prontas (ex.: as requisições salvas, com os valores usados). */
export function postmanCollection(opts: { name: string; baseUrl: string; auth: AuthInfo; items: PostmanItem[] }): string {
  const { auth } = opts;
  const item = opts.items.map((r) => {
    const headers = r.headers.filter(([k]) => k.toLowerCase() !== 'accept').map(([key, value]) => ({ key, value }));
    if (r.body && r.contentType && !headers.some((h) => h.key.toLowerCase() === 'content-type')) headers.push({ key: 'Content-Type', value: r.contentType });
    const path = r.path.startsWith('/') ? r.path : `/${r.path}`;
    const raw = `{{baseUrl}}${path}` + (r.query.length ? '?' + r.query.map(([k, v]) => `${k}=${v}`).join('&') : '');
    return {
      name: r.name,
      request: {
        method: r.method.toUpperCase(),
        header: headers,
        url: {
          raw,
          host: ['{{baseUrl}}'],
          path: path.split('/').filter(Boolean),
          query: r.query.map(([key, value]) => ({ key, value })),
        },
        ...(r.body ? { body: { mode: 'raw', raw: r.body, options: { raw: { language: r.contentType?.includes('json') ? 'json' : 'text' } } } } : {}),
      },
    };
  });
  const collection: Record<string, unknown> = {
    info: { name: opts.name, schema: 'https://schema.getpostman.com/json/collection/v2.1.0/collection.json' },
    item,
    variable: [{ key: 'baseUrl', value: opts.baseUrl }],
  };
  if (auth.type === 'apiKey') {
    collection['auth'] = { type: 'apikey', apikey: [{ key: 'key', value: auth.name }, { key: 'value', value: '{{apiKey}}' }, { key: 'in', value: auth.in }] };
  } else if (auth.type === 'bearer') {
    collection['auth'] = { type: 'bearer', bearer: [{ key: 'token', value: '{{token}}' }] };
  } else if (auth.type === 'basic') {
    collection['auth'] = { type: 'basic', basic: [{ key: 'username', value: '{{username}}' }, { key: 'password', value: '{{password}}' }] };
  }
  return JSON.stringify(collection, null, 2);
}

// ---------------------------------------------------------------- caminhos de JSON
export type JsonPath = (string | number)[];

/** results[0].title */
export function jsonPathText(path: JsonPath): string {
  return path
    .map((p, i) => (typeof p === 'number' ? `[${p}]` : /^[A-Za-z_$][\w$]*$/.test(p) ? (i === 0 ? p : `.${p}`) : `[${JSON.stringify(p)}]`))
    .join('');
}

/**
 * Expressão do n8n para o campo: {{ $json.results[0].title }}.
 * Quando a resposta é uma lista, o n8n cria um item por elemento, então o índice inicial some.
 */
export function n8nExpression(fullPath: JsonPath): string {
  const path = typeof fullPath[0] === 'number' ? fullPath.slice(1) : fullPath;
  if (!path.length) return '{{ $json }}';
  const first = path[0];
  const head = typeof first === 'string' && /^[A-Za-z_$][\w$]*$/.test(first) ? `.${jsonPathText(path)}` : jsonPathText(path);
  return `{{ $json${head} }}`;
}

/** URL completa (com query) de uma requisição, como aparece no navegador. */
export function requestUrl(req: SnippetRequest): string {
  return fullUrl(req);
}

/** Hosts que o servidor do Docly não alcança em produção (a chamada sai direto do navegador). */
export function isPrivateUrl(url: string): boolean {
  let host: string;
  try {
    host = new URL(url).hostname.replace(/^\[|\]$/g, '');
  } catch {
    return false;
  }
  if (host === 'localhost' || host.endsWith('.localhost') || host.endsWith('.local') || host === '::1' || host === '0.0.0.0') return true;
  const m = host.match(/^(\d+)\.(\d+)\.\d+\.\d+$/);
  if (!m) return false;
  const [a, b] = [Number(m[1]), Number(m[2])];
  return a === 127 || a === 10 || (a === 192 && b === 168) || (a === 172 && b >= 16 && b <= 31) || (a === 169 && b === 254);
}
