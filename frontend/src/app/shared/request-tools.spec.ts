import { describe, expect, it } from 'vitest';
import { SnippetRequest } from './snippets';
import { AuthInfo, isPrivateUrl, jsonPathText, n8nExpression, postmanCollection, postmanEnvironment, toN8nWorkflow } from './request-tools';

const auth: AuthInfo = { type: 'apiKey', name: 'Authorization', in: 'header' };
const req: SnippetRequest = {
  method: 'post',
  url: 'https://api.exemplo.com/v1/crm/deals/123/notes/',
  query: [['account_id', '7']],
  headers: [
    ['Authorization', 'minha-chave'],
    ['X-Client-Id', '42'],
    ['accept', 'application/json'],
    ['content-type', 'application/json'],
  ],
  body: '{"text":"Cliente pediu retorno"}',
  contentType: 'application/json',
};

const node = (json: string) => JSON.parse(json).nodes[0];

describe('n8n', () => {
  it('gera um nó HTTP Request com credencial do n8n', () => {
    const n = node(toN8nWorkflow(req, { name: 'Criar nota', auth, mode: 'credential' }));
    expect(n.type).toBe('n8n-nodes-base.httpRequest');
    expect(n.name).toBe('Criar nota');
    expect(n.parameters.method).toBe('POST');
    expect(n.parameters.url).toBe(req.url);
    expect(n.parameters.authentication).toBe('genericCredentialType');
    expect(n.parameters.genericAuthType).toBe('httpHeaderAuth');
    expect(n.parameters.queryParameters.parameters).toEqual([{ name: 'account_id', value: '7' }]);
    // a chave não vai para o workflow, e accept/content-type o n8n define sozinho
    expect(n.parameters.headerParameters.parameters).toEqual([{ name: 'X-Client-Id', value: '42' }]);
    expect(n.parameters.specifyBody).toBe('json');
    expect(JSON.parse(n.parameters.jsonBody)).toEqual({ text: 'Cliente pediu retorno' });
  });

  it('leva a chave junto no modo inline e omite o método GET', () => {
    const n = node(toN8nWorkflow({ ...req, method: 'get', body: null }, { name: 'x', auth, mode: 'inline' }));
    expect(n.parameters.method).toBeUndefined();
    expect(n.parameters.authentication).toBeUndefined();
    expect(n.parameters.headerParameters.parameters).toContainEqual({ name: 'Authorization', value: 'minha-chave' });
    expect(n.parameters.sendBody).toBeUndefined();
  });

  it('converte corpo form-urlencoded em pares', () => {
    const n = node(toN8nWorkflow({ ...req, body: 'email=a%40b.com&x=1', contentType: 'application/x-www-form-urlencoded' }, { name: 'x', auth, mode: 'credential' }));
    expect(n.parameters.contentType).toBe('form-urlencoded');
    expect(n.parameters.bodyParameters.parameters).toEqual([{ name: 'email', value: 'a@b.com' }, { name: 'x', value: '1' }]);
  });

  it('usa a credencial certa para query e basic', () => {
    const q = node(toN8nWorkflow({ ...req, query: [['token', 'abc']] }, { name: 'x', auth: { type: 'apiKey', name: 'token', in: 'query' }, mode: 'credential' }));
    expect(q.parameters.genericAuthType).toBe('httpQueryAuth');
    expect(q.parameters.sendQuery).toBeUndefined();
    const b = node(toN8nWorkflow({ ...req, headers: [['Authorization', 'Basic eDp5']] }, { name: 'x', auth: { type: 'basic', name: 'Authorization', in: 'header' }, mode: 'credential' }));
    expect(b.parameters.genericAuthType).toBe('httpBasicAuth');
    expect(b.parameters.sendHeaders).toBeUndefined();
  });

  it('monta expressões do n8n a partir do caminho no JSON', () => {
    expect(n8nExpression(['count'])).toBe('{{ $json.count }}');
    expect(n8nExpression(['results', 0, 'person', 'name'])).toBe('{{ $json.results[0].person.name }}');
    expect(n8nExpression(['first name'])).toBe('{{ $json["first name"] }}');
    expect(n8nExpression([0, 'id'])).toBe('{{ $json.id }}'); // lista vira um item por elemento
    expect(jsonPathText(['results', 0, 'id'])).toBe('results[0].id');
  });
});

describe('Postman', () => {
  it('gera ambiente com as variáveis da coleção exportada', () => {
    const env = JSON.parse(postmanEnvironment({ name: 'CRM · Sandbox', baseUrl: 'https://sandbox.x', auth, credential: 'k' }));
    expect(env._postman_variable_scope).toBe('environment');
    expect(env.values).toContainEqual({ key: 'baseUrl', value: 'https://sandbox.x', type: 'default', enabled: true });
    expect(env.values).toContainEqual({ key: 'apiKey', value: 'k', type: 'secret', enabled: true });
  });

  it('gera coleção com as requisições salvas', () => {
    const col = JSON.parse(postmanCollection({
      name: 'Minhas requisições', baseUrl: 'https://api.x', auth,
      items: [{ name: 'Abertas', method: 'get', path: '/v1/crm/deals/', query: [['status', '0']], headers: [['X-Client-Id', '42']], body: null, contentType: null }],
    }));
    expect(col.item[0].request.url.raw).toBe('{{baseUrl}}/v1/crm/deals/?status=0');
    expect(col.item[0].request.url.path).toEqual(['v1', 'crm', 'deals']);
    expect(col.auth.type).toBe('apikey');
  });
});

describe('isPrivateUrl', () => {
  it('reconhece endereços locais e de rede interna', () => {
    for (const u of ['http://localhost:8000/v1', 'http://127.0.0.1:8000', 'http://192.168.0.10', 'http://10.1.2.3', 'http://crm.local', 'http://172.20.0.5']) {
      expect(isPrivateUrl(u)).toBe(true);
    }
    for (const u of ['https://api.exemplo.com', 'http://172.32.0.1', 'nada']) {
      expect(isPrivateUrl(u)).toBe(false);
    }
  });
});
