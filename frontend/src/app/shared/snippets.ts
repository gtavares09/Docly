/** Geração de exemplos de código para cada linguagem a partir de uma requisição. */

export interface SnippetRequest {
  method: string;
  url: string; // URL completa sem query string
  query: [string, string][];
  headers: [string, string][];
  body: string | null;
  contentType: string | null;
}

export interface SnippetLang {
  id: string;
  label: string;
  hl: string;
}

export const SNIPPET_LANGS: SnippetLang[] = [
  { id: 'shell', label: 'cURL', hl: 'bash' },
  { id: 'node', label: 'Node.js', hl: 'javascript' },
  { id: 'python', label: 'Python', hl: 'python' },
  { id: 'php', label: 'PHP', hl: 'php' },
  { id: 'go', label: 'Go', hl: 'go' },
  { id: 'ruby', label: 'Ruby', hl: 'ruby' },
  { id: 'java', label: 'Java', hl: 'java' },
  { id: 'csharp', label: 'C#', hl: 'csharp' },
];

export function fullUrl(req: SnippetRequest): string {
  if (!req.query.length) return req.url;
  const qs = req.query.map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(v)}`).join('&');
  return `${req.url}${req.url.includes('?') ? '&' : '?'}${qs}`;
}

function parsedJsonBody(req: SnippetRequest): unknown | undefined {
  if (!req.body || !req.contentType?.includes('json')) return undefined;
  try {
    return JSON.parse(req.body);
  } catch {
    return undefined;
  }
}

const sq = (s: string) => `'${s.replace(/'/g, `'\\''`)}'`;
const dq = (s: string) => JSON.stringify(s);
const indent = (text: string, pad: string) => text.split('\n').map((l, i) => (i === 0 ? l : pad + l)).join('\n');

function toPython(v: unknown, level = 0): string {
  const pad = '    '.repeat(level + 1);
  const end = '    '.repeat(level);
  if (v === null || v === undefined) return 'None';
  if (v === true) return 'True';
  if (v === false) return 'False';
  if (typeof v === 'number') return String(v);
  if (typeof v === 'string') return JSON.stringify(v);
  if (Array.isArray(v)) {
    if (!v.length) return '[]';
    return `[\n${v.map((x) => pad + toPython(x, level + 1)).join(',\n')}\n${end}]`;
  }
  const entries = Object.entries(v as Record<string, unknown>);
  if (!entries.length) return '{}';
  return `{\n${entries.map(([k, x]) => `${pad}${JSON.stringify(k)}: ${toPython(x, level + 1)}`).join(',\n')}\n${end}}`;
}

function toJs(v: unknown, level = 0): string {
  // JSON com chaves sem aspas quando possível
  const pad = '  '.repeat(level + 1);
  const end = '  '.repeat(level);
  if (v === null || v === undefined) return 'null';
  if (typeof v !== 'object') return typeof v === 'string' ? sq(v).replace(/'\\''/g, "\\'") : String(v);
  if (Array.isArray(v)) {
    if (!v.length) return '[]';
    return `[\n${v.map((x) => pad + toJs(x, level + 1)).join(',\n')}\n${end}]`;
  }
  const entries = Object.entries(v as Record<string, unknown>);
  if (!entries.length) return '{}';
  const key = (k: string) => (/^[A-Za-z_$][\w$]*$/.test(k) ? k : sq(k));
  return `{\n${entries.map(([k, x]) => `${pad}${key(k)}: ${toJs(x, level + 1)}`).join(',\n')}\n${end}}`;
}

const compactBody = (req: SnippetRequest) => {
  const parsed = parsedJsonBody(req);
  return parsed !== undefined ? JSON.stringify(parsed) : req.body || '';
};

const prettyBody = (req: SnippetRequest) => {
  const parsed = parsedJsonBody(req);
  return parsed !== undefined ? JSON.stringify(parsed, null, 2) : req.body || '';
};

function curl(req: SnippetRequest): string {
  const lines = [`curl --request ${req.method.toUpperCase()}`, `     --url ${sq(fullUrl(req))}`];
  for (const [k, v] of req.headers) lines.push(`     --header ${sq(`${k}: ${v}`)}`);
  if (req.body) {
    const body = prettyBody(req);
    lines.push(body.includes('\n') ? `     --data '\n${body.replace(/'/g, `'\\''`)}\n'` : `     --data ${sq(body)}`);
  }
  return lines.join(' \\\n');
}

function node(req: SnippetRequest): string {
  const parsed = parsedJsonBody(req);
  const headers = req.headers.length ? `{\n${req.headers.map(([k, v]) => `    ${/^[A-Za-z_$][\w$]*$/.test(k) ? k : sq(k)}: ${sq(v)}`).join(',\n')}\n  }` : '{}';
  const opts = [`  method: '${req.method.toUpperCase()}'`, `  headers: ${headers}`];
  if (req.body) opts.push(parsed !== undefined ? `  body: JSON.stringify(${indent(toJs(parsed, 1), '')})` : `  body: ${sq(req.body)}`);
  return `const url = ${sq(fullUrl(req))};
const options = {
${opts.join(',\n')}
};

fetch(url, options)
  .then(res => res.json())
  .then(json => console.log(json))
  .catch(err => console.error(err));`;
}

function python(req: SnippetRequest): string {
  const parsed = parsedJsonBody(req);
  const out = ['import requests', '', `url = ${dq(req.url)}`, ''];
  const call = [`requests.${req.method.toLowerCase()}(url`];
  if (req.query.length) {
    out.push(`params = ${toPython(Object.fromEntries(req.query))}`);
    call.push('params=params');
  }
  if (req.body) {
    if (parsed !== undefined) {
      out.push(`payload = ${toPython(parsed)}`);
      call.push('json=payload');
    } else {
      out.push(`payload = ${dq(req.body)}`);
      call.push('data=payload');
    }
  }
  const headers = req.headers.filter(([k]) => !(parsed !== undefined && k.toLowerCase() === 'content-type'));
  if (headers.length) {
    out.push(`headers = ${toPython(Object.fromEntries(headers))}`);
    call.push('headers=headers');
  }
  out.push('', `response = ${call.join(', ')})`, '', 'print(response.text)');
  return out.join('\n');
}

function php(req: SnippetRequest): string {
  const opts: string[] = [];
  if (req.body) opts.push(`  'body' => ${sq(compactBody(req))},`);
  if (req.headers.length) opts.push(`  'headers' => [\n${req.headers.map(([k, v]) => `    ${sq(k)} => ${sq(v)},`).join('\n')}\n  ],`);
  return `<?php
require_once('vendor/autoload.php');

$client = new \\GuzzleHttp\\Client();

$response = $client->request('${req.method.toUpperCase()}', ${sq(fullUrl(req))}${opts.length ? `, [\n${opts.join('\n')}\n]` : ''});

echo $response->getBody();`;
}

function go(req: SnippetRequest): string {
  const hasBody = !!req.body;
  const imports = ['"fmt"', '"io"', '"net/http"', ...(hasBody ? ['"strings"'] : [])].map((i) => `\t${i}`).join('\n');
  const body = prettyBody(req);
  const bodyLine = hasBody ? (body.includes('`') ? `\tpayload := strings.NewReader(${dq(body)})\n\n` : `\tpayload := strings.NewReader(\`${body}\`)\n\n`) : '';
  return `package main

import (
${imports}
)

func main() {
\turl := ${dq(fullUrl(req))}

${bodyLine}\treq, _ := http.NewRequest(${dq(req.method.toUpperCase())}, url, ${hasBody ? 'payload' : 'nil'})

${req.headers.map(([k, v]) => `\treq.Header.Add(${dq(k)}, ${dq(v)})`).join('\n')}

\tres, _ := http.DefaultClient.Do(req)

\tdefer res.Body.Close()
\tbody, _ := io.ReadAll(res.Body)

\tfmt.Println(string(body))
}`;
}

function ruby(req: SnippetRequest): string {
  const m = req.method.toLowerCase();
  const cls = m.charAt(0).toUpperCase() + m.slice(1);
  const lines = [
    "require 'uri'",
    "require 'net/http'",
    '',
    `url = URI(${dq(fullUrl(req))})`,
    '',
    'http = Net::HTTP.new(url.host, url.port)',
    `http.use_ssl = ${fullUrl(req).startsWith('https') ? 'true' : 'false'}`,
    '',
    `request = Net::HTTP::${cls}.new(url)`,
    ...req.headers.map(([k, v]) => `request[${dq(k)}] = ${sq(v)}`),
  ];
  if (req.body) lines.push(`request.body = ${dq(compactBody(req))}`);
  lines.push('', 'response = http.request(request)', 'puts response.read_body');
  return lines.join('\n');
}

function java(req: SnippetRequest): string {
  const publisher = req.body ? `HttpRequest.BodyPublishers.ofString(${dq(compactBody(req))})` : 'HttpRequest.BodyPublishers.noBody()';
  return `HttpRequest request = HttpRequest.newBuilder()
    .uri(URI.create(${dq(fullUrl(req))}))
${req.headers.map(([k, v]) => `    .header(${dq(k)}, ${dq(v)})`).join('\n')}
    .method(${dq(req.method.toUpperCase())}, ${publisher})
    .build();
HttpResponse<String> response = HttpClient.newHttpClient()
    .send(request, HttpResponse.BodyHandlers.ofString());
System.out.println(response.body());`;
}

function csharp(req: SnippetRequest): string {
  const m = req.method.toLowerCase();
  const method = m.charAt(0).toUpperCase() + m.slice(1);
  const headers = req.headers.filter(([k]) => k.toLowerCase() !== 'content-type');
  const content = req.body
    ? `,
    Content = new StringContent(${dq(compactBody(req))})
    {
        Headers =
        {
            ContentType = new MediaTypeHeaderValue(${dq(req.contentType || 'application/json')})
        }
    }`
    : '';
  return `using System.Net.Http.Headers;

var client = new HttpClient();
var request = new HttpRequestMessage
{
    Method = HttpMethod.${method},
    RequestUri = new Uri(${dq(fullUrl(req))}),
    Headers =
    {
${headers.map(([k, v]) => `        { ${dq(k)}, ${dq(v)} },`).join('\n')}
    }${content}
};
using (var response = await client.SendAsync(request))
{
    response.EnsureSuccessStatusCode();
    var body = await response.Content.ReadAsStringAsync();
    Console.WriteLine(body);
}`;
}

const GENERATORS: Record<string, (r: SnippetRequest) => string> = { shell: curl, node, python, php, go, ruby, java, csharp };

export function generateSnippet(lang: string, req: SnippetRequest): string {
  return (GENERATORS[lang] ?? curl)(req);
}
