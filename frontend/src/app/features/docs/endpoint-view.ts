import { NgTemplateOutlet } from '@angular/common';
import { ChangeDetectionStrategy, Component, OnInit, computed, effect, inject, input, signal, untracked } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { DomSanitizer } from '@angular/platform-browser';
import { errorMessage } from '../../core/api.service';
import { ApiParam, JsonSchema, ParamIn, PublicPage, TryItResult } from '../../core/models';
import { ToastService, copyText, persist, store } from '../../core/ui.service';
import { Icon } from '../../shared/icon';
import { JsonTree } from '../../shared/json-tree';
import { N8nAuthMode, n8nCredentialLabel, requestUrl, toN8nWorkflow } from '../../shared/request-tools';
import { highlight } from '../../shared/markdown';
import { MarkdownView } from '../../shared/markdown-view';
import { InlineMdPipe } from '../../shared/pipes';
import { childProps, formatBytes, formatValue, isComplex, isRequired, prettyJson, sampleFromSchema, schemaType, typeLabel } from '../../shared/schema';
import { SNIPPET_LANGS, SnippetRequest, generateSnippet } from '../../shared/snippets';
import { ConsoleRequest, ConsoleStore, FormState } from './console-store';
import { DocsStore } from './docs-store';
import { PageActions } from './page-actions';
import { PageFooter } from './page-footer';

const IN_LABELS: Record<ParamIn, string> = {
  path: 'Parâmetros de path',
  query: 'Parâmetros de query',
  header: 'Headers',
  cookie: 'Cookies',
};

type EndpointTab = 'try' | 'docs';
const TAB_KEY = 'docly:endpoint-tab';

@Component({
  selector: 'app-endpoint-view',
  imports: [FormsModule, NgTemplateOutlet, Icon, MarkdownView, InlineMdPipe, PageFooter, PageActions, JsonTree],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './endpoint-view.html',
  host: { '(document:click)': 'n8nMenu.set(false)' },
})
export class EndpointView implements OnInit {
  private sanitizer = inject(DomSanitizer);
  private toast = inject(ToastService);
  protected store = inject(DocsStore);
  protected cs = inject(ConsoleStore);

  readonly page = input.required<PublicPage>();

  // helpers expostos ao template
  protected readonly typeLabel = typeLabel;
  protected readonly isComplex = isComplex;
  protected readonly childProps = childProps;
  protected readonly isRequired = isRequired;
  protected readonly schemaType = schemaType;
  protected readonly formatValue = formatValue;
  protected readonly formatBytes = formatBytes;
  protected readonly inLabels = IN_LABELS;

  protected readonly project = computed(() => this.store.project()!);
  protected readonly spec = computed(() => this.page().api);
  protected readonly method = computed(() => this.page().method);

  // ---------------------------------------------------------------- estado do Try It
  protected readonly values = signal<Record<string, string>>({});
  protected readonly bodyValues = signal<Record<string, string>>({});
  protected readonly bodyMode = signal<'form' | 'json'>('form');
  protected readonly bodyJson = signal('');
  protected readonly expanded = signal<Record<string, boolean>>({});
  protected readonly showSecret = signal(false);
  protected readonly lang = signal<string>(store('docly:lang', 'shell'));
  // ambientes
  protected readonly managingEnvs = signal(false);
  protected newEnvName = '';
  protected newEnvUrl = '';
  protected readonly envError = signal('');
  // copiar para o n8n / salvar
  protected readonly n8nMenu = signal(false);
  protected readonly n8nMode = signal<N8nAuthMode>(store('docly:n8n-mode', 'credential'));
  protected readonly saving = signal(false);
  protected saveName = '';
  protected saveAsNew = false;
  protected readonly respView = signal<'tree' | 'text'>(store('docly:resp-view', 'tree'));
  protected readonly result = signal<TryItResult | null>(null);
  protected readonly sending = signal(false);
  protected readonly sendError = signal('');
  protected readonly exampleStatus = signal('');
  protected readonly showHeaders = signal(false);
  protected readonly copied = signal('');

  protected readonly baseUrl = this.cs.baseUrl;
  protected readonly credential = this.cs.credential;
  protected readonly credentialUser = this.cs.credentialUser;
  protected readonly activeSaved = computed(() => {
    const id = this.cs.activeSavedId();
    return id ? (this.cs.saved().find((s) => s.id === id && s.pageSlug === this.page().slug) ?? null) : null;
  });

  protected readonly groups = computed(() => {
    const params = this.spec().parameters ?? [];
    return (['path', 'query', 'header', 'cookie'] as ParamIn[])
      .map((loc) => ({ loc, label: IN_LABELS[loc], params: params.filter((p) => p.in === loc) }))
      .filter((g) => g.params.length);
  });

  protected readonly body = computed(() => this.spec().requestBody);
  protected readonly bodyIsObject = computed(() => {
    const b = this.body();
    return !!b && schemaType(b.schema) === 'object' && Object.keys(b.schema.properties ?? {}).length > 0;
  });

  // ---------------------------------------------------------------- abas "Testar" / "Documentação"
  /** A aba "Documentação" só existe quando o endpoint tem texto além dos campos. */
  protected readonly hasDocs = computed(() => !!this.page().content?.trim());
  /** Escolha do leitor; vale para todos os endpoints (fica no navegador). */
  private readonly tabChoice = signal<EndpointTab>(store<EndpointTab>(TAB_KEY, 'try') === 'docs' ? 'docs' : 'try');
  protected readonly tab = computed<EndpointTab>(() => (this.hasDocs() ? this.tabChoice() : 'try'));
  /** Campos preenchíveis (parâmetros + campos de primeiro nível do corpo), mostrados na aba "Testar". */
  protected readonly fieldCount = computed(() => {
    const b = this.body();
    const bodyFields = !b ? 0 : this.bodyIsObject() ? Object.keys(b.schema.properties ?? {}).length : 1;
    return (this.spec().parameters?.length ?? 0) + bodyFields;
  });

  protected readonly langs = computed(() => {
    const enabled = this.project().languages?.length ? this.project().languages : SNIPPET_LANGS.map((l) => l.id);
    return SNIPPET_LANGS.filter((l) => enabled.includes(l.id));
  });
  protected readonly currentLang = computed(() => this.langs().find((l) => l.id === this.lang()) ?? this.langs()[0] ?? SNIPPET_LANGS[0]);

  protected readonly pathSegments = computed(() => {
    const path = this.page().path || '/';
    return path.split(/(\{[^}]+\})/).filter(Boolean).map((part) => ({ text: part, param: part.startsWith('{') && part.endsWith('}') }));
  });

  protected readonly authLabel = computed(() => {
    const p = this.project();
    switch (p.auth_type) {
      case 'apiKey':
        return `API key no ${p.auth_in === 'query' ? 'query' : 'header'} ${p.auth_name}`;
      case 'bearer':
        return 'Bearer token';
      case 'basic':
        return 'Basic auth';
      default:
        return '';
    }
  });

  /** Corpo montado a partir do formulário (modo form) ou do JSON (modo json). */
  protected readonly builtBody = computed<{ text: string | null; error: string }>(() => {
    const b = this.body();
    if (!b) return { text: null, error: '' };
    const isJson = b.contentType.includes('json');
    if (this.bodyMode() === 'json' || !this.bodyIsObject()) {
      const raw = this.bodyJson().trim();
      if (!raw) return { text: null, error: '' };
      if (isJson) {
        try {
          return { text: JSON.stringify(JSON.parse(raw)), error: '' };
        } catch {
          return { text: raw, error: 'JSON inválido' };
        }
      }
      return { text: raw, error: '' };
    }
    const obj = this.buildObject(b.schema, '');
    if (!Object.keys(obj).length) return { text: null, error: '' };
    if (b.contentType.includes('x-www-form-urlencoded')) {
      const text = Object.entries(obj)
        .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(typeof v === 'string' ? v : JSON.stringify(v))}`)
        .join('&');
      return { text, error: '' };
    }
    return { text: JSON.stringify(obj), error: '' };
  });

  /** Partes da requisição sem a URL base e sem a credencial (o que fica salvo e vai para o histórico). */
  protected readonly parts = computed(() => {
    const vals = this.values();
    const path = (this.page().path || '/').replace(/\{([^}]+)\}/g, (m, name) => (vals[`path:${name}`] ? encodeURIComponent(vals[`path:${name}`]) : m));
    const query: [string, string][] = [];
    const headers: [string, string][] = [];
    for (const prm of this.spec().parameters ?? []) {
      const v = vals[`${prm.in}:${prm.name}`];
      if (!v) continue;
      if (prm.in === 'query') query.push([prm.name, v]);
      if (prm.in === 'header') headers.push([prm.name, v]);
      if (prm.in === 'cookie') headers.push(['Cookie', `${prm.name}=${v}`]);
    }
    const ok = this.spec().responses?.find((r) => r.status.startsWith('2'));
    headers.push(['accept', ok?.contentType || 'application/json']);
    const built = this.builtBody();
    const contentType = this.body()?.contentType ?? null;
    if (built.text !== null && contentType) headers.push(['content-type', contentType]);
    return { path, query, headers, body: built.text, contentType };
  });

  protected readonly request = computed<SnippetRequest>(() => {
    const parts = this.parts();
    const auth = this.cs.authParts(true);
    return {
      method: this.method(),
      url: `${this.baseUrl()}${parts.path}`,
      query: [...auth.query, ...parts.query],
      headers: [...auth.headers, ...parts.headers],
      body: parts.body,
      contentType: parts.contentType,
    };
  });

  /** Exemplo escrito à mão para a linguagem atual (tem prioridade sobre o gerado). */
  protected readonly customSample = computed(() => (this.spec().codeSamples ?? []).find((c) => c.lang === this.currentLang().id && c.code.trim()) ?? null);
  protected readonly snippet = computed(() => this.customSample()?.code ?? generateSnippet(this.currentLang().id, this.request()));
  protected readonly snippetHtml = computed(() => this.sanitizer.bypassSecurityTrustHtml(highlight(this.snippet(), this.currentLang().hl)));

  protected readonly examples = computed(() => (this.spec().responses ?? []).filter((r) => r.example));
  protected readonly currentExample = computed(() => {
    const list = this.examples();
    return list.find((r) => r.status === this.exampleStatus()) ?? list[0] ?? null;
  });
  protected readonly exampleHtml = computed(() => {
    const ex = this.currentExample();
    return ex ? this.sanitizer.bypassSecurityTrustHtml(highlight(prettyJson(ex.example), ex.contentType.includes('json') ? 'json' : 'xml')) : '';
  });
  /** Resposta como JSON (para a árvore), ou undefined quando não é JSON. */
  protected readonly resultJson = computed<unknown>(() => {
    const r = this.result();
    if (!r || !r.body.trim() || r.truncated) return undefined;
    try {
      return JSON.parse(r.body);
    } catch {
      return undefined;
    }
  });
  protected readonly resultHtml = computed(() => {
    const r = this.result();
    if (!r) return '';
    const ct = Object.entries(r.headers).find(([k]) => k.toLowerCase() === 'content-type')?.[1] ?? '';
    const isJson = ct.includes('json') || /^\s*[[{]/.test(r.body);
    return this.sanitizer.bypassSecurityTrustHtml(highlight(isJson ? prettyJson(r.body) : r.body, isJson ? 'json' : ct.includes('html') || ct.includes('xml') ? 'xml' : ''));
  });

  constructor() {
    // "Abrir" no painel de requisições: restaura os valores nesta página.
    effect(() => {
      const pending = this.cs.pending();
      if (!pending || pending.pageSlug !== this.page().slug) return;
      untracked(() => {
        this.applyForm(pending.form);
        this.cs.pending.set(null);
      });
    });
  }

  private applyForm(f: FormState) {
    this.values.set({ ...f.values });
    this.bodyValues.set({ ...f.bodyValues });
    this.bodyJson.set(f.bodyJson);
    this.bodyMode.set(this.bodyIsObject() ? f.bodyMode : 'json');
    this.result.set(null);
    this.sendError.set('');
  }

  private formState(): FormState {
    return { values: this.values(), bodyValues: this.bodyValues(), bodyMode: this.bodyMode(), bodyJson: this.bodyJson() };
  }

  ngOnInit() {
    // Link com âncora (#titulo) aponta para o texto da documentação: abre nessa aba para a rolagem achar o título.
    if (location.hash && this.hasDocs()) this.tabChoice.set('docs');
    // Pré-preenche parâmetros de path com exemplos para o Try It funcionar de primeira.
    const vals: Record<string, string> = {};
    for (const p of this.spec().parameters ?? []) {
      if (p.in === 'path' && p.schema?.example !== undefined) vals[`path:${p.name}`] = formatValue(p.schema.example);
    }
    this.values.set(vals);
    const b = this.body();
    if (b) {
      const bodyVals: Record<string, string> = {};
      this.collectExamples(b.schema, '', bodyVals);
      this.bodyValues.set(bodyVals);
      const example = b.example ?? sampleFromSchema(b.schema);
      this.bodyJson.set(example === null || example === undefined ? '' : typeof example === 'string' ? example : JSON.stringify(example, null, 2));
      if (!this.bodyIsObject()) this.bodyMode.set('json');
    }
  }

  private collectExamples(schema: JsonSchema, prefix: string, out: Record<string, string>) {
    for (const [name, prop] of Object.entries(schema.properties ?? {})) {
      const key = prefix ? `${prefix}.${name}` : name;
      if (schemaType(prop) === 'object' && prop.properties) this.collectExamples(prop, key, out);
      else if (prop.example !== undefined) out[key] = formatValue(prop.example);
    }
  }

  private coerce(raw: string, schema: JsonSchema): unknown {
    const t = schemaType(schema);
    if (t === 'integer' || t === 'number') {
      const n = Number(raw);
      return raw.trim() !== '' && !Number.isNaN(n) ? n : raw;
    }
    if (t === 'boolean') return raw === 'true';
    if (t === 'array') {
      const trimmed = raw.trim();
      if (trimmed.startsWith('[')) {
        try {
          return JSON.parse(trimmed);
        } catch {
          return raw;
        }
      }
      return trimmed.split(',').map((x) => this.coerce(x.trim(), schema.items ?? { type: 'string' }));
    }
    if (t === 'object') {
      try {
        return JSON.parse(raw);
      } catch {
        return raw;
      }
    }
    return raw;
  }

  private buildObject(schema: JsonSchema, prefix: string): Record<string, unknown> {
    const vals = this.bodyValues();
    const out: Record<string, unknown> = {};
    for (const [name, prop] of Object.entries(schema.properties ?? {})) {
      const key = prefix ? `${prefix}.${name}` : name;
      if (schemaType(prop) === 'object' && prop.properties && Object.keys(prop.properties).length) {
        const child = this.buildObject(prop, key);
        if (Object.keys(child).length) out[name] = child;
      } else {
        const raw = vals[key];
        if (raw === undefined || raw === '') continue;
        out[name] = this.coerce(raw, prop);
      }
    }
    return out;
  }

  // ---------------------------------------------------------------- interações

  protected setValue(p: ApiParam, value: string) {
    this.values.update((v) => ({ ...v, [`${p.in}:${p.name}`]: value }));
  }

  protected value(p: ApiParam): string {
    return this.values()[`${p.in}:${p.name}`] ?? '';
  }

  protected setBodyValue(key: string, value: string) {
    this.bodyValues.update((v) => ({ ...v, [key]: value }));
  }

  protected setCredential(value: string) {
    this.cs.setCredential(value);
  }

  protected setCredentialUser(value: string) {
    this.cs.setCredentialUser(value);
  }

  protected selectEnv(id: string) {
    this.cs.selectEnv(id);
    this.result.set(null);
  }

  protected addEnv() {
    const env = this.cs.addEnv(this.newEnvName, this.newEnvUrl);
    if (!env) {
      this.envError.set('Informe uma URL começando com http:// ou https://');
      return;
    }
    this.newEnvName = '';
    this.newEnvUrl = '';
    this.envError.set('');
    this.managingEnvs.set(false);
  }

  protected setTab(tab: EndpointTab) {
    this.tabChoice.set(tab);
    persist(TAB_KEY, tab);
  }

  protected setLang(id: string) {
    this.lang.set(id);
    persist('docly:lang', id);
  }

  protected switchBodyMode(mode: 'form' | 'json') {
    if (mode === 'json' && this.bodyMode() === 'form') {
      const built = this.builtBody().text;
      if (built) this.bodyJson.set(prettyJson(built));
    }
    this.bodyMode.set(mode);
  }

  protected toggle(key: string) {
    this.expanded.update((e) => ({ ...e, [key]: !e[key] }));
  }

  protected enumValues(s: JsonSchema | undefined): string[] {
    return (s?.enum ?? []).map((v) => formatValue(v));
  }

  protected placeholderFor(s: JsonSchema | undefined): string {
    if (!s) return '';
    if (s.default !== undefined) return formatValue(s.default);
    if (s.example !== undefined) return formatValue(s.example);
    const t = schemaType(s);
    if (t === 'array') return 'valor1, valor2';
    if (t === 'object') return '{ }';
    return s.format ?? '';
  }

  protected statusClass(status: string | number): string {
    return `s${String(status).charAt(0)}`;
  }

  protected async copy(text: string, tag: string) {
    if (await copyText(text)) {
      this.copied.set(tag);
      setTimeout(() => this.copied.set(''), 1400);
    }
  }

  protected fullUrlText(): string {
    return `${this.baseUrl()}${this.page().path}`;
  }

  // ---------------------------------------------------------------- copiar para o n8n e outros formatos
  protected async copyN8n(mode: N8nAuthMode = this.n8nMode()) {
    this.n8nMenu.set(false);
    this.n8nMode.set(mode);
    persist('docly:n8n-mode', mode);
    const auth = this.cs.auth();
    const json = toN8nWorkflow(this.request(), { name: this.page().title, auth, mode });
    if (!(await copyText(json))) return;
    this.copied.set('n8n');
    setTimeout(() => this.copied.set(''), 1600);
    const cred = mode === 'credential' && auth.type !== 'none' ? ` Depois, escolha uma credencial ${n8nCredentialLabel(auth)}.` : '';
    this.toast.show(`Nó do n8n copiado. Clique no canvas do n8n e cole com ${this.isMac ? '⌘' : 'Ctrl'}+V.${cred}`, 'info', 6000);
  }

  protected async copyAs(kind: 'curl' | 'url' | 'body') {
    this.n8nMenu.set(false);
    const req = this.request();
    const text = kind === 'curl' ? generateSnippet('shell', req) : kind === 'url' ? requestUrl(req) : prettyJson(req.body ?? '');
    if (await copyText(text)) {
      this.toast.show(kind === 'curl' ? 'cURL copiado. No n8n, use "Import cURL" no nó HTTP Request; no Postman, Import > Raw text.' : kind === 'url' ? 'URL copiada.' : 'Corpo copiado.');
    }
  }

  protected readonly isMac = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent);
  protected readonly n8nExample = '{{ $json.id }}';

  // ---------------------------------------------------------------- requisições salvas
  protected openSave() {
    const active = this.activeSaved();
    this.saveName = active?.name ?? this.page().title;
    this.saveAsNew = false;
    this.saving.set(true);
  }

  protected confirmSave() {
    const parts = this.parts();
    const active = this.activeSaved();
    this.cs.save(
      {
        name: this.saveName.trim() || this.page().title,
        pageSlug: this.page().slug, pageTitle: this.page().title, method: this.method(),
        path: parts.path, query: parts.query, headers: parts.headers, body: parts.body, contentType: parts.contentType,
        form: this.formState(),
      },
      active && !this.saveAsNew ? active.id : null,
    );
    this.saving.set(false);
    this.toast.show('Requisição salva. Abra "Requisições" no topo para repetir com um clique.');
  }

  private historyItem(): Omit<ConsoleRequest, 'id' | 'at'> {
    const parts = this.parts();
    return {
      name: this.activeSaved()?.name ?? this.page().title,
      pageSlug: this.page().slug, pageTitle: this.page().title, method: this.method(),
      path: parts.path, query: parts.query, headers: parts.headers, body: parts.body, contentType: parts.contentType,
      form: this.formState(),
    };
  }

  protected setRespView(v: 'tree' | 'text') {
    this.respView.set(v);
    persist('docly:resp-view', v);
  }

  protected async send() {
    const b = this.builtBody();
    if (b.error) {
      this.sendError.set('O corpo da requisição não é um JSON válido.');
      return;
    }
    const missing = (this.spec().parameters ?? []).filter((p) => p.required && !this.value(p)).map((p) => p.name);
    if (!this.baseUrl()) {
      this.sendError.set('Esta API não tem URL base configurada. Adicione um ambiente em "Ambiente" acima.');
      return;
    }
    this.sending.set(true);
    this.sendError.set(missing.length ? `Atenção: parâmetros obrigatórios vazios: ${missing.join(', ')}.` : '');
    const item = this.historyItem();
    try {
      const result = await this.cs.send({ method: this.method(), path: item.path, query: item.query, headers: item.headers, body: item.body });
      this.result.set(result);
      this.cs.record(item, result);
    } catch (e) {
      this.result.set(null);
      const msg = e instanceof Error ? e.message : errorMessage(e, 'Não foi possível completar a requisição.');
      this.sendError.set(msg);
      this.cs.record(item, null, e);
    } finally {
      this.sending.set(false);
    }
  }

  protected clearResult() {
    this.result.set(null);
    this.sendError.set('');
  }

  protected headerEntries(r: TryItResult): [string, string][] {
    return Object.entries(r.headers);
  }

  protected async copyResponse() {
    const r = this.result();
    if (r && (await copyText(this.resultJson() !== undefined ? prettyJson(r.body) : r.body))) {
      this.copied.set('resp');
      setTimeout(() => this.copied.set(''), 1400);
    }
  }
}
