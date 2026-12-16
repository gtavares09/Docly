import DOMPurify from 'dompurify';
import hljs from 'highlight.js/lib/core';
import bash from 'highlight.js/lib/languages/bash';
import csharp from 'highlight.js/lib/languages/csharp';
import go from 'highlight.js/lib/languages/go';
import http from 'highlight.js/lib/languages/http';
import java from 'highlight.js/lib/languages/java';
import javascript from 'highlight.js/lib/languages/javascript';
import json from 'highlight.js/lib/languages/json';
import php from 'highlight.js/lib/languages/php';
import python from 'highlight.js/lib/languages/python';
import ruby from 'highlight.js/lib/languages/ruby';
import sql from 'highlight.js/lib/languages/sql';
import typescript from 'highlight.js/lib/languages/typescript';
import xml from 'highlight.js/lib/languages/xml';
import yaml from 'highlight.js/lib/languages/yaml';
import { Marked, Token, TokenizerAndRendererExtension, Tokens } from 'marked';
import { iconSvg } from './icon';

hljs.registerLanguage('bash', bash);
hljs.registerLanguage('csharp', csharp);
hljs.registerLanguage('go', go);
hljs.registerLanguage('http', http);
hljs.registerLanguage('java', java);
hljs.registerLanguage('javascript', javascript);
hljs.registerLanguage('json', json);
hljs.registerLanguage('php', php);
hljs.registerLanguage('python', python);
hljs.registerLanguage('ruby', ruby);
hljs.registerLanguage('sql', sql);
hljs.registerLanguage('typescript', typescript);
hljs.registerLanguage('xml', xml);
hljs.registerLanguage('yaml', yaml);

const LANG_ALIASES: Record<string, string> = {
  sh: 'bash', shell: 'bash', curl: 'bash', zsh: 'bash', js: 'javascript', node: 'javascript', jsx: 'javascript',
  ts: 'typescript', py: 'python', rb: 'ruby', cs: 'csharp', 'c#': 'csharp', html: 'xml', yml: 'yaml', golang: 'go',
};

const LANG_LABELS: Record<string, string> = {
  bash: 'Shell', javascript: 'JavaScript', typescript: 'TypeScript', python: 'Python', php: 'PHP', go: 'Go',
  ruby: 'Ruby', java: 'Java', csharp: 'C#', json: 'JSON', http: 'HTTP', xml: 'XML', yaml: 'YAML', sql: 'SQL',
};

export interface TocItem {
  id: string;
  text: string;
  level: number;
}

export function escapeHtml(s: string): string {
  return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

export function slugifyHeading(text: string): string {
  return (
    text
      .normalize('NFKD')
      .replace(/[̀-ͯ]/g, '')
      .toLowerCase()
      .replace(/<[^>]+>/g, '')
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-+|-+$/g, '') || 'secao'
  );
}

export function highlight(code: string, lang?: string): string {
  const l = normalizeLang(lang);
  if (l && hljs.getLanguage(l)) {
    try {
      return hljs.highlight(code, { language: l, ignoreIllegals: true }).value;
    } catch {
      /* cai no escape simples */
    }
  }
  return escapeHtml(code);
}

export function normalizeLang(lang?: string): string {
  const l = (lang || '').toLowerCase().trim();
  return LANG_ALIASES[l] || l;
}

function parseInfo(info?: string): { lang: string; title: string } {
  const raw = (info || '').trim();
  const [first, ...rest] = raw.split(/\s+/);
  const lang = normalizeLang(first);
  const title = rest.join(' ') || LANG_LABELS[lang] || first || '';
  return { lang, title };
}

let tabGroupSeq = 0;

function codeBlockHtml(blocks: Tokens.Code[]): string {
  const group = `cg${++tabGroupSeq}`;
  const parsed = blocks.map((b) => ({ ...parseInfo(b.lang), text: b.text }));
  const tabs =
    parsed.length > 1
      ? parsed
          .map((p, i) => `<button type="button" class="code-tab${i === 0 ? ' active' : ''}" data-tab="${group}-${i}">${escapeHtml(p.title || `Exemplo ${i + 1}`)}</button>`)
          .join('')
      : `<span>${escapeHtml(parsed[0].title)}</span>`;
  const panes = parsed
    .map((p, i) => `<pre class="code-pane" data-pane="${group}-${i}"${i === 0 ? '' : ' hidden'}><code class="hljs">${highlight(p.text, p.lang)}</code></pre>`)
    .join('');
  return `<div class="code-block" data-group="${group}"><div class="code-head">${tabs}<button type="button" class="code-copy" data-copy>Copiar</button></div>${panes}</div>`;
}

const CALLOUTS: Record<string, { kind: string; icon: string; title: string }> = {
  NOTE: { kind: 'note', icon: 'info', title: 'Observação' },
  INFO: { kind: 'note', icon: 'info', title: 'Informação' },
  TIP: { kind: 'tip', icon: 'bulb', title: 'Dica' },
  SUCCESS: { kind: 'success', icon: 'check', title: 'Sucesso' },
  WARNING: { kind: 'warning', icon: 'alert', title: 'Atenção' },
  CAUTION: { kind: 'warning', icon: 'alert', title: 'Cuidado' },
  DANGER: { kind: 'danger', icon: 'octagon', title: 'Perigo' },
  IMPORTANT: { kind: 'danger', icon: 'octagon', title: 'Importante' },
};
// Compatibilidade com a sintaxe de callouts do ReadMe (emoji no início do blockquote)
const EMOJI_CALLOUTS: Record<string, string> = { '📘': 'NOTE', 'ℹ️': 'NOTE', '👍': 'TIP', '✅': 'SUCCESS', '🚧': 'WARNING', '⚠️': 'WARNING', '❗️': 'DANGER', '❗': 'DANGER' };

function calloutHtml(inner: string): string | null {
  const m = inner.match(/^\s*<p>(?:\[!(\w+)\]|(📘|ℹ️|👍|✅|🚧|⚠️|❗️|❗))[ \t]*([^\n<]*)(?:\n|<br>)?([\s\S]*)$/u);
  if (!m) return null;
  const key = (m[1] || EMOJI_CALLOUTS[m[2]] || '').toUpperCase();
  const cfg = CALLOUTS[key];
  if (!cfg) return null;
  const title = m[3].trim() || cfg.title;
  let body = m[4].trim();
  if (body === '</p>') body = '';
  else if (body && !body.startsWith('<')) body = `<p>${body}`;
  else if (body.startsWith('</p>')) body = body.slice(4);
  return `<div class="callout ${cfg.kind}"><div class="callout-icon">${iconSvg(cfg.icon, 18)}</div><div class="callout-body"><p class="callout-title">${title}</p>${body}</div></div>`;
}

/** Agrupa blocos de código consecutivos em abas (estilo "code tabs"). */
function groupCodeTokens(tokens: Token[]): Token[] {
  const out: Token[] = [];
  let i = 0;
  while (i < tokens.length) {
    const t = tokens[i];
    if (t.type === 'code') {
      const group: Tokens.Code[] = [t as Tokens.Code];
      let j = i + 1;
      while (j < tokens.length) {
        if (tokens[j].type === 'space' && tokens[j + 1]?.type === 'code') j++;
        if (tokens[j]?.type === 'code') {
          group.push(tokens[j] as Tokens.Code);
          j++;
        } else break;
      }
      out.push({ type: 'html', block: true, pre: false, raw: '', text: codeBlockHtml(group) } as Tokens.HTML);
      i = j;
    } else {
      out.push(t);
      i++;
    }
  }
  return out;
}


/* ------------------------------------------------------------------ componentes (:::steps, :::cards, :::tabs, :::accordion) */
interface Segment {
  title: string;
  tokens: Token[];
}

interface ContainerToken {
  type: 'container';
  raw: string;
  kind: 'steps' | 'cards' | 'tabs' | 'accordion';
  arg: string;
  tokens: Token[];
  segments: Segment[];
  cards: { title: string; href: string; desc: string }[];
}

const OPEN_RE = /^:::(steps|cards|tabs|accordion)[ \t]*([^\n]*)\n/;
const FENCE_RE = /^\s*(```|~~~)/;

/** Encontra o ":::" que fecha o bloco, ignorando cercas de código e blocos aninhados. */
function findClose(src: string, from: number): { innerEnd: number; end: number } | null {
  let depth = 1;
  let inFence = false;
  let pos = from;
  while (pos <= src.length) {
    const nl = src.indexOf('\n', pos);
    const line = src.slice(pos, nl === -1 ? src.length : nl);
    if (FENCE_RE.test(line)) inFence = !inFence;
    else if (!inFence) {
      if (/^:::(steps|cards|tabs|accordion)\b/.test(line)) depth++;
      else if (/^:::\s*$/.test(line)) {
        depth--;
        if (depth === 0) return { innerEnd: pos, end: nl === -1 ? src.length : nl + 1 };
      }
    }
    if (nl === -1) break;
    pos = nl + 1;
  }
  return null;
}

/** Divide o conteúdo por linhas-marcador (fora de cercas de código). */
function splitBy(body: string, marker: RegExp): { title: string; text: string }[] {
  const out: { title: string; text: string }[] = [];
  let inFence = false;
  let current: { title: string; lines: string[] } | null = null;
  for (const line of body.split('\n')) {
    if (FENCE_RE.test(line)) inFence = !inFence;
    const m = !inFence ? marker.exec(line) : null;
    if (m) {
      if (current) out.push({ title: current.title, text: current.lines.join('\n') });
      current = { title: m[1].trim(), lines: [] };
    } else if (current) current.lines.push(line);
  }
  if (current) out.push({ title: current.title, text: current.lines.join('\n') });
  return out;
}

const containerExtension: TokenizerAndRendererExtension = {
  name: 'container',
  level: 'block',
  start(src: string) {
    return src.match(/^:::(steps|cards|tabs|accordion)/m)?.index;
  },
  tokenizer(src: string) {
    const open = OPEN_RE.exec(src);
    if (!open) return undefined;
    const close = findClose(src, open[0].length);
    if (!close) return undefined;
    const body = src.slice(open[0].length, close.innerEnd);
    const token: ContainerToken = {
      type: 'container', raw: src.slice(0, close.end), kind: open[1] as ContainerToken['kind'], arg: open[2].trim(),
      tokens: [], segments: [], cards: [],
    };
    if (token.kind === 'steps' || token.kind === 'tabs') {
      const parts = splitBy(body, token.kind === 'steps' ? /^###\s+(.+)$/ : /^@tab\s+(.+)$/);
      token.segments = parts.map((p) => ({ title: p.title, tokens: this.lexer.blockTokens(p.text, []) }));
    } else if (token.kind === 'cards') {
      for (const line of body.split('\n')) {
        const m = /^\s*[-*]\s+\[([^\]]+)\]\(([^)\s]+)\)\s*(.*)$/.exec(line);
        if (m) token.cards.push({ title: m[1], href: m[2], desc: m[3] });
      }
    } else {
      token.tokens = this.lexer.blockTokens(body, []);
    }
    return token as unknown as Tokens.Generic;
  },
  renderer(generic: Tokens.Generic) {
    const token = generic as unknown as ContainerToken;
    const group = `md${++tabGroupSeq}`;
    switch (token.kind) {
      case 'steps':
        return `<ol class="md-steps">${token.segments
          .map((s, i) => `<li class="md-step"><span class="md-step-num" aria-hidden="true">${i + 1}</span><div class="md-step-body"><p class="md-step-title">${escapeHtml(s.title)}</p>${this.parser.parse(s.tokens)}</div></li>`)
          .join('')}</ol>`;
      case 'tabs':
        return `<div class="md-tabs" data-mdgroup="${group}"><div class="md-tabs-head" role="tablist">${token.segments
          .map((s, i) => `<button type="button" role="tab" class="md-tab${i === 0 ? ' active' : ''}" data-mdtab="${group}-${i}">${escapeHtml(s.title)}</button>`)
          .join('')}</div>${token.segments
          .map((s, i) => `<div class="md-tab-pane" data-mdpane="${group}-${i}"${i === 0 ? '' : ' hidden'}>${this.parser.parse(s.tokens)}</div>`)
          .join('')}</div>`;
      case 'cards':
        return `<div class="md-cards">${token.cards
          .map((c) => {
            const external = /^https?:\/\//.test(c.href);
            return `<a class="md-card" href="${escapeHtml(c.href)}"${external ? ' target="_blank" rel="noopener noreferrer"' : ''}><span class="md-card-title">${escapeHtml(c.title)}</span>${c.desc ? `<span class="md-card-desc">${escapeHtml(c.desc)}</span>` : ''}</a>`;
          })
          .join('')}</div>`;
      default:
        return `<details class="md-accordion"><summary>${escapeHtml(token.arg || 'Detalhes')}</summary><div class="md-accordion-body">${this.parser.parse(token.tokens)}</div></details>`;
    }
  },
};

export function renderMarkdown(src: string): { html: string; toc: TocItem[] } {
  const toc: TocItem[] = [];
  const used = new Map<string, number>();
  const md = new Marked({ gfm: true, breaks: false });
  md.use({ extensions: [containerExtension] });
  md.use({
    renderer: {
      heading({ tokens, depth }) {
        const inner = this.parser.parseInline(tokens);
        const text = inner.replace(/<[^>]+>/g, '');
        let id = slugifyHeading(text);
        const n = used.get(id) ?? 0;
        used.set(id, n + 1);
        if (n) id = `${id}-${n}`;
        if (depth === 2 || depth === 3) toc.push({ id, text, level: depth });
        return `<h${depth} id="${id}"><a class="anchor" href="#${id}" aria-hidden="true">#</a>${inner}</h${depth}>`;
      },
      blockquote({ tokens }) {
        const inner = this.parser.parse(tokens);
        return calloutHtml(inner) ?? `<blockquote>${inner}</blockquote>`;
      },
      link({ href, title, tokens }) {
        const text = this.parser.parseInline(tokens);
        const external = /^https?:\/\//.test(href);
        const t = title ? ` title="${escapeHtml(title)}"` : '';
        return `<a href="${escapeHtml(href)}"${t}${external ? ' target="_blank" rel="noopener noreferrer"' : ''}>${text}</a>`;
      },
      code(token) {
        return codeBlockHtml([token]);
      },
    },
  });
  const lexed = md.lexer(src || '');
  const tokens = Object.assign(groupCodeTokens(lexed), { links: lexed.links });
  const raw = md.parser(tokens);
  const html = DOMPurify.sanitize(raw, { ADD_ATTR: ['target', 'data-tab', 'data-pane', 'data-group', 'data-copy', 'data-mdtab', 'data-mdpane', 'data-mdgroup'] });
  return { html, toc };
}

const inlineMd = new Marked({ gfm: true });

/** Markdown de uma linha (descrições de parâmetros), sanitizado. */
export function renderInline(src: string): string {
  if (!src) return '';
  const html = inlineMd.parseInline(src) as string;
  return DOMPurify.sanitize(html);
}
