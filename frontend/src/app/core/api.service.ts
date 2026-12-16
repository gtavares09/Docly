import { HttpClient, HttpErrorResponse, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import {
  AskSource,
  AuthConfig,
  AuthResponse,
  QualityReport,
  Revision,
  Version,
  ChangelogEntry,
  HttpMethod,
  ImportResult,
  Page,
  Project,
  ProjectStats,
  ProjectTree,
  PublicNav,
  PublicPage,
  PublicProjectItem,
  SearchHit,
  Section,
  TreeCategory,
  TryItRequest,
  TryItResult,
  User,
} from './models';

/** Extrai uma mensagem legível de um erro HTTP do backend. */
export function errorMessage(err: unknown, fallback = 'Algo deu errado. Tente novamente.'): string {
  if (err instanceof HttpErrorResponse) {
    if (err.status === 0) return 'Não foi possível falar com o servidor. Verifique sua conexão e se o backend está no ar.';
    if (err.status === 429) return typeof err.error?.detail === 'string' ? err.error.detail : 'Muitas requisições. Aguarde alguns segundos.';
    const detail = err.error?.detail;
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail) && detail[0]?.msg) {
      const loc = Array.isArray(detail[0].loc) ? detail[0].loc.slice(1).join('.') : '';
      return loc ? `${loc}: ${detail[0].msg}` : detail[0].msg;
    }
  }
  return fallback;
}

@Injectable({ providedIn: 'root' })
export class ApiService {
  private http = inject(HttpClient);

  private get<T>(url: string, params?: Record<string, string | number | boolean | null | undefined>) {
    const clean = params ? Object.fromEntries(Object.entries(params).filter(([, v]) => v !== null && v !== undefined && v !== '')) : undefined;
    return firstValueFrom(this.http.get<T>(url, { params: clean ? new HttpParams({ fromObject: clean as Record<string, string> }) : undefined }));
  }
  private post<T>(url: string, body: unknown) {
    return firstValueFrom(this.http.post<T>(url, body));
  }
  private patch<T>(url: string, body: unknown) {
    return firstValueFrom(this.http.patch<T>(url, body));
  }
  private del(url: string) {
    return firstValueFrom(this.http.delete<void>(url));
  }

  // portal público (sem login)
  publicProjects() {
    return this.get<PublicProjectItem[]>('/api/public/projects');
  }

  // auth
  login(email: string, password: string) {
    return this.post<AuthResponse>('/api/auth/login', { email, password });
  }
  me() {
    return this.get<User>('/api/auth/me');
  }
  authConfig() {
    return this.get<AuthConfig>('/api/auth/config');
  }
  updateMe(name: string) {
    return this.patch<User>('/api/auth/me', { name });
  }
  changePassword(current_password: string, new_password: string) {
    return this.post<void>('/api/auth/password', { current_password, new_password });
  }

  // projetos
  projects() {
    return this.get<Project[]>('/api/projects');
  }
  project(id: number) {
    return this.get<Project>(`/api/projects/${id}`);
  }
  createProject(data: { name: string; slug?: string; description?: string }) {
    return this.post<Project>('/api/projects', data);
  }
  updateProject(id: number, data: Partial<Project>) {
    return this.patch<Project>(`/api/projects/${id}`, data);
  }
  deleteProject(id: number) {
    return this.del(`/api/projects/${id}`);
  }
  tree(id: number, versionId?: number | null) {
    return this.get<ProjectTree>(`/api/projects/${id}/tree`, { version_id: versionId });
  }

  // versões
  versions(projectId: number) {
    return this.get<Version[]>(`/api/projects/${projectId}/versions`);
  }
  createVersion(projectId: number, data: { name: string; fork_from_id?: number | null; is_beta?: boolean }) {
    return this.post<Version>(`/api/projects/${projectId}/versions`, data);
  }
  updateVersion(projectId: number, versionId: number, data: Partial<Version>) {
    return this.patch<Version>(`/api/projects/${projectId}/versions/${versionId}`, data);
  }
  deleteVersion(projectId: number, versionId: number) {
    return this.del(`/api/projects/${projectId}/versions/${versionId}`);
  }

  quality(projectId: number, versionId?: number | null) {
    return this.get<QualityReport>(`/api/projects/${projectId}/quality`, { version_id: versionId });
  }
  reorder(id: number, items: { id: number; type: 'category' | 'page'; order: number; category_id?: number }[]) {
    return this.post<void>(`/api/projects/${id}/reorder`, { items });
  }
  stats(id: number) {
    return this.get<ProjectStats>(`/api/projects/${id}/stats`);
  }
  importSpec(
    id: number,
    source: { file?: File; url?: string; content?: string },
    opts: { mode: 'sync' | 'merge' | 'replace'; versionId?: number | null; createChangelog?: boolean; dryRun?: boolean; newHidden?: boolean },
  ) {
    const form = new FormData();
    if (source.file) form.append('file', source.file);
    if (source.url) form.append('url', source.url);
    if (source.content) form.append('content', source.content);
    form.append('mode', opts.mode);
    form.append('create_changelog', String(opts.createChangelog ?? true));
    if (opts.versionId) form.append('version_id', String(opts.versionId));
    if (opts.dryRun) form.append('dry_run', 'true');
    if (opts.newHidden !== undefined) form.append('new_hidden', String(opts.newHidden));
    return this.post<ImportResult>(`/api/projects/${id}/import`, form);
  }
  setPagesVisibility(projectId: number, pageIds: number[], hidden: boolean) {
    return this.post<void>(`/api/projects/${projectId}/pages/visibility`, { page_ids: pageIds, hidden });
  }
  createSyncKey(projectId: number) {
    return this.post<{ key: string; hint: string }>(`/api/projects/${projectId}/sync-key`, {});
  }
  revokeSyncKey(projectId: number) {
    return this.del(`/api/projects/${projectId}/sync-key`);
  }
  exportSpec(id: number, versionId?: number | null) {
    return this.get<Record<string, unknown>>(`/api/projects/${id}/export/openapi.json`, { version_id: versionId });
  }
  exportSpecYaml(id: number, versionId?: number | null) {
    const params = versionId ? new HttpParams({ fromObject: { version_id: String(versionId) } }) : undefined;
    return firstValueFrom(this.http.get(`/api/projects/${id}/export/openapi.yaml`, { params, responseType: 'text' }));
  }
  exportPostman(id: number, versionId?: number | null) {
    return this.get<Record<string, unknown>>(`/api/projects/${id}/export/postman.json`, { version_id: versionId });
  }

  // categorias e páginas
  /** Com `parentId`, a categoria nova fica dentro dessa (subcategoria). */
  createCategory(projectId: number, title: string, section: Section, versionId?: number | null, parentId?: number | null) {
    return this.post<TreeCategory>(`/api/projects/${projectId}/categories`, { title, section, version_id: versionId, parent_id: parentId ?? null });
  }
  updateCategory(id: number, change: { title?: string; hidden?: boolean }) {
    return this.patch<TreeCategory>(`/api/categories/${id}`, change);
  }
  deleteCategory(id: number) {
    return this.del(`/api/categories/${id}`);
  }
  createPage(projectId: number, data: { category_id: number; title: string; kind: 'doc' | 'endpoint'; method?: HttpMethod; path?: string; parent_id?: number }) {
    return this.post<Page>(`/api/projects/${projectId}/pages`, data);
  }
  page(id: number) {
    return this.get<Page>(`/api/pages/${id}`);
  }
  updatePage(id: number, data: Partial<Page> & { clear_parent?: boolean }) {
    return this.patch<Page>(`/api/pages/${id}`, data);
  }
  duplicatePage(id: number) {
    return this.post<Page>(`/api/pages/${id}/duplicate`, {});
  }
  deletePage(id: number) {
    return this.del(`/api/pages/${id}`);
  }
  revisions(pageId: number) {
    return this.get<Revision[]>(`/api/pages/${pageId}/revisions`);
  }
  restoreRevision(pageId: number, revisionId: number) {
    return this.post<Page>(`/api/pages/${pageId}/revisions/${revisionId}/restore`, {});
  }

  // changelog
  changelog(projectId: number) {
    return this.get<ChangelogEntry[]>(`/api/projects/${projectId}/changelog`);
  }
  createChangelog(projectId: number, data: Partial<ChangelogEntry>) {
    return this.post<ChangelogEntry>(`/api/projects/${projectId}/changelog`, data);
  }
  updateChangelog(id: number, data: Partial<ChangelogEntry>) {
    return this.patch<ChangelogEntry>(`/api/changelog/${id}`, data);
  }
  deleteChangelog(id: number) {
    return this.del(`/api/changelog/${id}`);
  }

  upload(file: File) {
    const form = new FormData();
    form.append('file', file);
    return this.post<{ url: string; name: string }>('/api/uploads', form);
  }

  // público
  publicNav(slug: string, version: string | null, preview = false) {
    return this.get<PublicNav>(`/api/public/projects/${slug}`, { version, preview: preview || null });
  }
  publicPage(slug: string, section: Section, pageSlug: string, version: string | null, preview = false) {
    return this.get<PublicPage>(`/api/public/projects/${slug}/${section}/${pageSlug}`, { version, preview: preview || null });
  }
  search(slug: string, q: string, version: string | null, track = false) {
    return this.get<SearchHit[]>(`/api/public/projects/${slug}/search`, { q, version, track: track || null });
  }
  publicChangelog(slug: string) {
    return this.get<ChangelogEntry[]>(`/api/public/projects/${slug}/changelog`);
  }
  feedback(slug: string, pageId: number, helpful: boolean, comment = '') {
    return this.post<void>(`/api/public/projects/${slug}/feedback`, { page_id: pageId, helpful, comment });
  }
  tryIt(req: TryItRequest) {
    return this.post<TryItResult>('/api/tryit', req);
  }
}

export interface AskHandlers {
  sources(list: AskSource[]): void;
  delta(text: string): void;
  reset(): void;
  error(message: string): void;
  done(): void;
}

/** Faz a pergunta ao assistente e consome a resposta em streaming (Server-Sent Events). */
export async function askDocs(
  slug: string,
  body: { question: string; history: { role: 'user' | 'assistant'; content: string }[]; version: string | null },
  on: AskHandlers,
  signal?: AbortSignal,
): Promise<void> {
  let res: Response;
  try {
    res = await fetch(`/api/public/projects/${slug}/ask`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'text/event-stream',
        ...(localStorage.getItem('docly:token') ? { Authorization: `Bearer ${localStorage.getItem('docly:token')}` } : {}),
      },
      body: JSON.stringify(body),
      signal,
    });
  } catch (e) {
    if ((e as Error).name !== 'AbortError') on.error('Não foi possível falar com o servidor.');
    return;
  }
  if (!res.ok || !res.body) {
    const data = await res.json().catch(() => null);
    on.error(typeof data?.detail === 'string' ? data.detail : 'O assistente não está disponível agora.');
    return;
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  for (;;) {
    let chunk: ReadableStreamReadResult<Uint8Array>;
    try {
      chunk = await reader.read();
    } catch {
      return;
    }
    if (chunk.done) break;
    buffer += decoder.decode(chunk.value, { stream: true });
    let idx: number;
    while ((idx = buffer.indexOf('\n\n')) >= 0) {
      const raw = buffer.slice(0, idx);
      buffer = buffer.slice(idx + 2);
      const event = /^event: (.*)$/m.exec(raw)?.[1];
      const dataLine = /^data: (.*)$/m.exec(raw)?.[1];
      if (!event || dataLine === undefined) continue;
      const data = JSON.parse(dataLine);
      if (event === 'sources') on.sources(data);
      else if (event === 'delta') on.delta(data.text);
      else if (event === 'reset') on.reset();
      else if (event === 'error') on.error(data.message);
      else if (event === 'done') on.done();
    }
  }
}
