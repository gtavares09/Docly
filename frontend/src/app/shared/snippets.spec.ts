import { describe, expect, it } from 'vitest';
import { SnippetRequest, fullUrl, generateSnippet } from './snippets';

const req: SnippetRequest = {
  method: 'post',
  url: 'https://api.exemplo.com/v1/customers',
  query: [['page', '2'], ['q', 'a b']],
  headers: [['token', "it's"], ['content-type', 'application/json']],
  body: JSON.stringify({ name: 'Ana', active: true, tags: ['x'], extra: null }),
  contentType: 'application/json',
};

describe('snippets', () => {
  it('monta a URL com query string codificada', () => {
    expect(fullUrl(req)).toBe('https://api.exemplo.com/v1/customers?page=2&q=a%20b');
  });

  it('cURL escapa aspas simples e inclui o corpo', () => {
    const code = generateSnippet('shell', req);
    expect(code).toContain("--request POST");
    expect(code).toContain(`'token: it'\\''s'`);
    expect(code).toContain('"name": "Ana"');
  });

  it('Python converte JSON para literais Python', () => {
    const code = generateSnippet('python', req);
    expect(code).toContain('"active": True');
    expect(code).toContain('"extra": None');
    expect(code).toContain('requests.post(url, params=params, json=payload, headers=headers)');
    expect(code).not.toContain('content-type');
  });

  it('gera código para todas as linguagens sem erro', () => {
    for (const lang of ['shell', 'node', 'python', 'php', 'go', 'ruby', 'java', 'csharp']) {
      expect(generateSnippet(lang, req).length).toBeGreaterThan(50);
    }
  });
});
