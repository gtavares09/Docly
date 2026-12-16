import { HttpErrorResponse } from '@angular/common/http';
import { Injectable, computed, effect, inject, signal, untracked } from '@angular/core';
import { ApiService, errorMessage } from '../../core/api.service';
import { HttpMethod, TryItResult } from '../../core/models';
import { persist, store } from '../../core/ui.service';
import { AuthInfo, isPrivateUrl } from '../../shared/request-tools';
import { DocsStore } from './docs-store';

/** Um destino para as chamadas: a URL base do projeto, um ambiente do projeto ou um criado pelo leitor. */
export interface ConsoleEnv {
  id: string;
  name: string;
  url: string;
  custom: boolean;
}

/** O que foi preenchido no Try It, para reabrir a página exatamente como estava. */
export interface FormState {
  values: Record<string, string>;
  bodyValues: Record<string, string>;
  bodyMode: 'form' | 'json';
  bodyJson: string;
}

/** Requisição salva ou do histórico. Guarda as partes sem a URL base e sem a credencial. */
export interface ConsoleRequest {
  id: string;
  name: string;
  pageSlug: string;
  pageTitle: string;
  method: HttpMethod;
  /** Caminho já com os valores (ex.: /v1/crm/deals/123/). */
  path: string;
  query: [string, string][];
  headers: [string, string][];
  body: string | null;
  contentType: string | null;
  form: FormState;
  at: number;
  last?: { status: number; elapsed: number; at: number; env: string };
}

export interface HistoryEntry extends ConsoleRequest {
  envName: string;
  status: number;
  elapsed: number;
  size: number;
  /** Começo da resposta, para rever sem reenviar. */
  preview: string;
  error?: string;
}

const HISTORY_MAX = 60;
const PREVIEW_MAX = 12_000;

const newId = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 7);

/** Estado do console do portal (ambientes, credenciais, requisições salvas e histórico), guardado no navegador. */
@Injectable()
export class ConsoleStore {
  private api = inject(ApiService);
  private docs = inject(DocsStore);

  readonly customEnvs = signal<ConsoleEnv[]>([]);
  readonly envId = signal('default');
  readonly credential = signal('');
  readonly credentialUser = signal('');
  readonly saved = signal<ConsoleRequest[]>([]);
  readonly history = signal<HistoryEntry[]>([]);
  readonly panelOpen = signal(false);
  /** Requisição a restaurar quando a página do endpoint abrir (vinda do painel de requisições). */
  readonly pending = signal<ConsoleRequest | null>(null);
  /** Requisição salva que está aberta no Try It (para "Salvar" atualizar em vez de duplicar). */
  readonly activeSavedId = signal<string | null>(null);

  readonly project = this.docs.project;
  private readonly slug = this.docs.slug;

  readonly envs = computed<ConsoleEnv[]>(() => {
    const p = this.project();
    if (!p) return [];
    const list: ConsoleEnv[] = [];
    if (p.base_url) list.push({ id: 'default', name: p.servers?.length ? 'Principal' : 'Padrão', url: p.base_url, custom: false });
    for (const s of p.servers ?? []) list.push({ id: `srv:${s.url}`, name: s.name, url: s.url, custom: false });
    return [...list, ...this.customEnvs()];
  });
  readonly env = computed<ConsoleEnv | null>(() => {
    const list = this.envs();
    return list.find((e) => e.id === this.envId()) ?? list[0] ?? null;
  });
  readonly baseUrl = computed(() => (this.env()?.url ?? '').replace(/\/+$/, ''));
  /** Ambiente local ou de rede interna (o mock server do próprio Docly não conta). */
  readonly direct = computed(() => isPrivateUrl(this.baseUrl()) && !this.baseUrl().includes('/api/mock/'));
  readonly auth = computed<AuthInfo>(() => {
    const p = this.project();
    return { type: p?.auth_type ?? 'none', name: p?.auth_name || 'Authorization', in: p?.auth_in ?? 'header' };
  });

  constructor() {
    // Carrega o que estava salvo para esta documentação.
    effect(() => {
      const slug = this.slug();
      if (!slug) return;
      untracked(() => {
        const customs = store<ConsoleEnv[]>(`docly:envs:${slug}`, []);
        // A antiga "URL base alterada" vira um ambiente personalizado.
        const legacy = store<string>(`docly:base:${slug}`, '');
        if (legacy && !customs.some((e) => e.url === legacy)) {
          customs.push({ id: `custom:${newId()}`, name: 'Personalizado', url: legacy, custom: true });
          persist(`docly:envs:${slug}`, customs);
          persist(`docly:env:${slug}`, customs[customs.length - 1].id);
          localStorage.removeItem(`docly:base:${slug}`);
        }
        this.customEnvs.set(customs);
        this.envId.set(store(`docly:env:${slug}`, 'default'));
        this.saved.set(store(`docly:saved:${slug}`, []));
        this.history.set(store(`docly:history:${slug}`, []));
      });
    });
    // A credencial é por ambiente (produção e sandbox costumam ter chaves diferentes).
    effect(() => {
      const key = this.credKey();
      if (!key) return;
      untracked(() => {
        this.credential.set(store(`docly:cred:${key}`, ''));
        this.credentialUser.set(store(`docly:cred-user:${key}`, ''));
      });
    });
  }

  /** O ambiente principal mantém a chave antiga, para quem já tinha credencial salva. */
  private readonly credKey = computed(() => {
    const slug = this.slug();
    const env = this.env();
    if (!slug) return '';
    return !env || env.id === 'default' ? slug : `${slug}@${env.url}`;
  });

  // ---------------------------------------------------------------- ambientes e credenciais
  selectEnv(id: string) {
    this.envId.set(id);
    persist(`docly:env:${this.slug()}`, id);
  }

  addEnv(name: string, url: string): ConsoleEnv | null {
    url = url.trim().replace(/\/+$/, '');
    if (!/^https?:\/\/[^/\s]+/.test(url)) return null;
    const env: ConsoleEnv = { id: `custom:${newId()}`, name: name.trim() || new URL(url).host, url, custom: true };
    this.customEnvs.update((l) => [...l, env]);
    persist(`docly:envs:${this.slug()}`, this.customEnvs());
    this.selectEnv(env.id);
    return env;
  }

  removeEnv(id: string) {
    this.customEnvs.update((l) => l.filter((e) => e.id !== id));
    persist(`docly:envs:${this.slug()}`, this.customEnvs());
    if (this.envId() === id) this.selectEnv('default');
  }

  setCredential(value: string) {
    this.credential.set(value);
    persist(`docly:cred:${this.credKey()}`, value);
  }

  setCredentialUser(value: string) {
    this.credentialUser.set(value);
    persist(`docly:cred-user:${this.credKey()}`, value);
  }

  credentialPlaceholder(): string {
    const t = this.auth().type;
    return t === 'bearer' ? 'SEU_TOKEN' : t === 'apiKey' ? 'SUA_CHAVE' : '';
  }

  /**
   * Partes de autenticação da requisição. Para exibir (snippets), usa um marcador quando não há credencial;
   * para enviar, não manda nada se a credencial estiver vazia.
   */
  authParts(forDisplay: boolean): { headers: [string, string][]; query: [string, string][] } {
    const a = this.auth();
    const cred = this.credential();
    const user = this.credentialUser();
    const headers: [string, string][] = [];
    const query: [string, string][] = [];
    if (a.type === 'none' || (!forDisplay && !cred && !(a.type === 'basic' && user))) return { headers, query };
    const value = cred || this.credentialPlaceholder();
    if (a.type === 'apiKey') (a.in === 'query' ? query : headers).push([a.name, value]);
    else if (a.type === 'bearer') headers.push(['Authorization', `Bearer ${value}`]);
    else if (a.type === 'basic') headers.push(['Authorization', `Basic ${user || cred ? btoa(`${user}:${cred}`) : 'BASE64_USUARIO_SENHA'}`]);
    return { headers, query };
  }

  // ---------------------------------------------------------------- envio
  /** Envia pelo proxy do Docly; endereços locais saem direto do navegador quando o servidor não os alcança. */
  async send(req: { method: HttpMethod; path: string; query: [string, string][]; headers: [string, string][]; body: string | null }): Promise<TryItResult> {
    const base = this.baseUrl();
    if (!base) throw new Error('Esta API não tem URL base configurada. Escolha ou adicione um ambiente.');
    const auth = this.authParts(false);
    const url = base + req.path;
    const headers = Object.fromEntries([...auth.headers, ...req.headers]);
    const query = Object.fromEntries([...auth.query, ...req.query]);
    if (this.direct()) {
      try {
        return await this.api.tryIt({ method: req.method, url, headers, query, body: req.body });
      } catch (e) {
        if (!(e instanceof HttpErrorResponse && e.status === 400 && String(e.error?.detail ?? '').includes('redes privadas'))) throw e;
        return this.sendFromBrowser(req.method, url, headers, query, req.body);
      }
    }
    return this.api.tryIt({ method: req.method, url, headers, query, body: req.body });
  }

  private async sendFromBrowser(method: HttpMethod, url: string, headers: Record<string, string>, query: Record<string, string>, body: string | null): Promise<TryItResult> {
    const target = new URL(url);
    for (const [k, v] of Object.entries(query)) target.searchParams.append(k, v);
    const start = performance.now();
    let res: Response;
    try {
      res = await fetch(target, { method: method.toUpperCase(), headers, body: body ?? undefined });
    } catch {
      throw new Error(
        `Não foi possível chamar ${target.host} direto do navegador. Confira se a API está rodando e se ela libera CORS para ${location.origin}.`,
      );
    }
    const raw = await res.text();
    const out: Record<string, string> = { 'x-docly-direct': 'true' };
    res.headers.forEach((v, k) => (out[k] = v));
    return {
      status: res.status, status_text: res.statusText, headers: out, body: raw.slice(0, 2 * 1024 * 1024),
      elapsed_ms: Math.round(performance.now() - start), size: new Blob([raw]).size, truncated: raw.length > 2 * 1024 * 1024,
    };
  }

  /** Executa uma requisição salva ou do histórico no ambiente atual e registra no histórico. */
  async run(r: ConsoleRequest): Promise<TryItResult> {
    try {
      const result = await this.send(r);
      this.record(r, result);
      if (this.saved().some((s) => s.id === r.id)) this.touchSaved(r.id, result);
      return result;
    } catch (e) {
      this.record(r, null, e);
      throw e;
    }
  }

  // ---------------------------------------------------------------- salvas
  save(r: Omit<ConsoleRequest, 'id' | 'at'>, updateId?: string | null): ConsoleRequest {
    const existing = updateId ? this.saved().find((s) => s.id === updateId) : undefined;
    const item: ConsoleRequest = { ...r, id: existing?.id ?? newId(), at: Date.now(), last: existing?.last };
    this.saved.update((l) => (existing ? l.map((s) => (s.id === existing.id ? item : s)) : [item, ...l]));
    this.persistSaved();
    this.activeSavedId.set(item.id);
    return item;
  }

  renameSaved(id: string, name: string) {
    this.saved.update((l) => l.map((s) => (s.id === id ? { ...s, name: name.trim() || s.name } : s)));
    this.persistSaved();
  }

  removeSaved(id: string) {
    this.saved.update((l) => l.filter((s) => s.id !== id));
    this.persistSaved();
    if (this.activeSavedId() === id) this.activeSavedId.set(null);
  }

  private touchSaved(id: string, result: TryItResult) {
    this.saved.update((l) => l.map((s) => (s.id === id ? { ...s, last: { status: result.status, elapsed: result.elapsed_ms, at: Date.now(), env: this.env()?.name ?? '' } } : s)));
    this.persistSaved();
  }

  private persistSaved() {
    persist(`docly:saved:${this.slug()}`, this.saved());
  }

  // ---------------------------------------------------------------- histórico
  record(r: Omit<ConsoleRequest, 'id' | 'at'> & { id?: string }, result: TryItResult | null, error?: unknown) {
    const entry: HistoryEntry = {
      ...r,
      id: newId(),
      at: Date.now(),
      envName: this.env()?.name ?? '',
      status: result?.status ?? 0,
      elapsed: result?.elapsed_ms ?? 0,
      size: result?.size ?? 0,
      preview: (result?.body ?? '').slice(0, PREVIEW_MAX),
      error: error ? (error instanceof Error ? error.message : errorMessage(error, 'Falha na requisição')) : undefined,
    };
    this.history.update((l) => [entry, ...l].slice(0, HISTORY_MAX));
    persist(`docly:history:${this.slug()}`, this.history());
  }

  clearHistory() {
    this.history.set([]);
    persist(`docly:history:${this.slug()}`, []);
  }

  removeHistory(id: string) {
    this.history.update((l) => l.filter((h) => h.id !== id));
    persist(`docly:history:${this.slug()}`, this.history());
  }

  /** Abre a página do endpoint com os valores da requisição. */
  restore(r: ConsoleRequest, fromSaved: boolean) {
    this.activeSavedId.set(fromSaved ? r.id : null);
    this.pending.set(r);
  }
}
