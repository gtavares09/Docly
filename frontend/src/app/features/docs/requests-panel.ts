import { ChangeDetectionStrategy, Component, computed, inject, output, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { errorMessage } from '../../core/api.service';
import { TryItResult } from '../../core/models';
import { ToastService, copyText } from '../../core/ui.service';
import { Icon } from '../../shared/icon';
import { JsonTree } from '../../shared/json-tree';
import { postmanCollection, toN8nWorkflow } from '../../shared/request-tools';
import { formatBytes, prettyJson } from '../../shared/schema';
import { ConsoleRequest, ConsoleStore, HistoryEntry } from './console-store';
import { DocsStore, METHOD_SHORT } from './docs-store';

interface RunState {
  loading: boolean;
  result?: TryItResult;
  json?: unknown;
  error?: string;
}

/** Painel "Requisições": as salvas (repetir com um clique) e o histórico do Try It. */
@Component({
  selector: 'app-requests-panel',
  imports: [FormsModule, Icon, JsonTree],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="ask-backdrop" (mousedown)="closed.emit()"></div>
    <aside class="ask-panel req-panel" role="dialog" aria-label="Minhas requisições" (keydown.escape)="closed.emit()">
      <header class="ask-head">
        <app-icon name="terminal" [size]="16" />
        <div class="ask-head-text">
          <strong>Minhas requisições</strong>
          <span class="faint">Salvas e histórico deste navegador · {{ shortcut }}</span>
        </div>
        <button class="btn btn-ghost btn-icon btn-sm" (click)="closed.emit()" aria-label="Fechar"><app-icon name="x" [size]="16" /></button>
      </header>

      <div class="req-toolbar">
        @if (cs.envs().length) {
          <label class="req-env" title="Ambiente usado ao executar">
            <app-icon name="globe" [size]="13" />
            <select [ngModel]="cs.env()?.id" (ngModelChange)="cs.selectEnv($event)" aria-label="Ambiente">
              @for (e of cs.envs(); track e.id) {
                <option [value]="e.id">{{ e.name }} · {{ e.url }}</option>
              }
            </select>
            <app-icon name="chevron-down" [size]="12" />
          </label>
        }
        @if (cs.auth().type !== 'none' && !cs.credential()) {
          <p class="req-warn"><app-icon name="key" [size]="13" /> Sem credencial para este ambiente. Preencha em qualquer página de endpoint.</p>
        }
        <div class="segmented req-tabs">
          <button [class.active]="tab() === 'saved'" (click)="tab.set('saved')">Salvas <span class="count">{{ cs.saved().length }}</span></button>
          <button [class.active]="tab() === 'history'" (click)="tab.set('history')">Histórico <span class="count">{{ cs.history().length }}</span></button>
        </div>
        <div class="req-search">
          <app-icon name="search" [size]="14" />
          <input class="input input-sm" [ngModel]="query()" (ngModelChange)="query.set($event)" placeholder="Filtrar por nome ou caminho" aria-label="Filtrar requisições" />
        </div>
      </div>

      <div class="req-body">
        @for (r of list(); track r.id) {
          @let run = runs()[r.id];
          <div class="req-item" [class.open]="!!run">
            <div class="req-line">
              <span class="method {{ r.method }}">{{ short[r.method] }}</span>
              <div class="req-text">
                @if (renaming() === r.id) {
                  <input class="input input-sm" [(ngModel)]="renameValue" (keydown.enter)="confirmRename(r)" (keydown.escape)="renaming.set(null)" (blur)="confirmRename(r)" aria-label="Novo nome" />
                } @else {
                  <strong [title]="r.pageTitle">{{ r.name }}</strong>
                }
                <code [title]="r.path + queryText(r)">{{ r.path }}{{ queryText(r) }}</code>
                <span class="req-meta">
                  @if (asHistory(r); as h) {
                    @if (h.status) {
                      <span class="status-code s{{ statusGroup(h.status) }}">{{ h.status }}</span> · {{ h.elapsed }} ms ·
                    } @else {
                      <span class="status-code s5">erro</span> ·
                    }
                    {{ h.envName }} · {{ ago(h.at) }}
                  } @else if (r.last; as last) {
                    última: <span class="status-code s{{ statusGroup(last.status) }}">{{ last.status }}</span> · {{ last.env }} · {{ ago(last.at) }}
                  } @else {
                    salva {{ ago(r.at) }}
                  }
                </span>
              </div>
              <div class="req-actions">
                <button class="btn btn-sm btn-primary" (click)="execute(r)" [disabled]="run?.loading" title="Executar no ambiente atual">
                  @if (run?.loading) {
                    <span class="spinner"></span>
                  } @else {
                    <app-icon name="play" [size]="11" />
                  }
                </button>
                <button class="btn btn-sm btn-ghost btn-icon" (click)="open(r)" title="Abrir no Try It com estes valores" aria-label="Abrir no Try It"><app-icon name="external" [size]="14" /></button>
                <button class="btn btn-sm btn-ghost btn-icon" (click)="copyN8n(r)" title="Copiar como nó do n8n" aria-label="Copiar como nó do n8n"><app-icon name="branch" [size]="14" /></button>
                <div class="menu-wrap">
                  <button class="btn btn-sm btn-ghost btn-icon" (click)="menu.set(menu() === r.id ? null : r.id); $event.stopPropagation()" aria-label="Mais ações"><app-icon name="more" [size]="14" /></button>
                  @if (menu() === r.id) {
                    <div class="menu right" (click)="$event.stopPropagation()">
                      @if (tab() === 'history') {
                        <button (click)="saveFromHistory(r)"><app-icon name="save" [size]="14" /> Salvar</button>
                        <button (click)="cs.removeHistory(r.id); menu.set(null)"><app-icon name="trash" [size]="14" /> Remover do histórico</button>
                      } @else {
                        <button (click)="startRename(r)"><app-icon name="pencil" [size]="14" /> Renomear</button>
                        <button (click)="cs.removeSaved(r.id); menu.set(null)"><app-icon name="trash" [size]="14" /> Excluir</button>
                      }
                    </div>
                  }
                </div>
              </div>
            </div>
            @if (run && !run.loading) {
              <div class="req-result">
                @if (run.error) {
                  <p class="ask-error">{{ run.error }}</p>
                } @else if (run.result; as res) {
                  <div class="req-result-head">
                    <span class="status-code s{{ statusGroup(res.status) }}">{{ res.status }} {{ res.status_text }}</span>
                    <span class="faint">{{ res.elapsed_ms }} ms · {{ bytes(res.size) }}</span>
                    <span class="spacer"></span>
                    <button class="link-btn" (click)="copyBody(res)">Copiar</button>
                    <button class="link-btn" (click)="closeRun(r.id)">Fechar</button>
                  </div>
                  @if (run.json !== undefined) {
                    <app-json-tree [value]="run.json" [depth]="1" />
                  } @else {
                    <pre class="req-pre">{{ res.body || '(sem corpo)' }}</pre>
                  }
                }
              </div>
            } @else if (!run && asHistory(r)?.preview && expandedPreview() === r.id) {
              <div class="req-result">
                <div class="req-result-head"><span class="faint">Resposta guardada</span><span class="spacer"></span><button class="link-btn" (click)="expandedPreview.set(null)">Fechar</button></div>
                <pre class="req-pre">{{ pretty(asHistory(r)!.preview) }}</pre>
              </div>
            }
            @if (!run && asHistory(r)?.preview && expandedPreview() !== r.id) {
              <button class="req-peek" (click)="expandedPreview.set(r.id)">Ver a resposta que veio</button>
            }
          </div>
        } @empty {
          <div class="req-empty">
            @if (query()) {
              <p>Nada encontrado para "{{ query() }}".</p>
            } @else if (tab() === 'saved') {
              <app-icon name="save" [size]="22" />
              <p><strong>Nenhuma requisição salva.</strong></p>
              <p>No Try It de um endpoint, preencha os parâmetros e clique em <strong>Salvar</strong>. A requisição volta aqui para rodar com um clique, em qualquer ambiente.</p>
            } @else {
              <app-icon name="history" [size]="22" />
              <p><strong>Histórico vazio.</strong></p>
              <p>Tudo o que você enviar pelo Try It aparece aqui, com status, tempo e o começo da resposta.</p>
            }
          </div>
        }
      </div>

      <footer class="req-foot">
        @if (tab() === 'saved' && cs.saved().length) {
          <button class="btn btn-sm" (click)="exportPostman()"><app-icon name="download" [size]="13" /> Exportar salvas para o Postman</button>
        }
        @if (tab() === 'history' && cs.history().length) {
          <button class="btn btn-sm btn-ghost" (click)="clearHistory()"><app-icon name="trash" [size]="13" /> Limpar histórico</button>
        }
        <span class="spacer"></span>
        <span class="faint">Credenciais nunca saem deste navegador.</span>
      </footer>
    </aside>
  `,
  host: { '(document:click)': 'menu.set(null)' },
})
export class RequestsPanel {
  protected cs = inject(ConsoleStore);
  private docs = inject(DocsStore);
  private router = inject(Router);
  private toast = inject(ToastService);
  readonly closed = output<void>();

  protected readonly short = METHOD_SHORT;
  protected readonly shortcut = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent) ? '⌘J' : 'Ctrl+J';
  protected readonly tab = signal<'saved' | 'history'>(this.cs.saved().length || !this.cs.history().length ? 'saved' : 'history');
  protected readonly runs = signal<Record<string, RunState>>({});
  protected readonly menu = signal<string | null>(null);
  protected readonly renaming = signal<string | null>(null);
  protected readonly expandedPreview = signal<string | null>(null);
  protected renameValue = '';
  protected readonly query = signal('');

  protected readonly list = computed<ConsoleRequest[]>(() => {
    const items: ConsoleRequest[] = this.tab() === 'saved' ? this.cs.saved() : this.cs.history();
    const q = this.query().trim().toLowerCase();
    if (!q) return items;
    return items.filter((r) => `${r.name} ${r.pageTitle} ${r.method} ${r.path}`.toLowerCase().includes(q));
  });

  protected asHistory(r: ConsoleRequest): HistoryEntry | null {
    return 'envName' in r ? (r as HistoryEntry) : null;
  }

  protected queryText(r: ConsoleRequest): string {
    return r.query.length ? '?' + r.query.map(([k, v]) => `${k}=${v}`).join('&') : '';
  }

  protected statusGroup(status: number): string {
    return String(status).charAt(0);
  }

  protected bytes(n: number): string {
    return formatBytes(n);
  }

  protected pretty(text: string): string {
    return prettyJson(text);
  }

  protected ago(at: number): string {
    const s = Math.round((Date.now() - at) / 1000);
    if (s < 60) return 'agora';
    if (s < 3600) return `há ${Math.floor(s / 60)} min`;
    if (s < 86400) return `há ${Math.floor(s / 3600)} h`;
    return new Date(at).toLocaleDateString('pt-BR', { day: '2-digit', month: 'short' });
  }

  protected async execute(r: ConsoleRequest) {
    this.runs.update((m) => ({ ...m, [r.id]: { loading: true } }));
    try {
      const result = await this.cs.run(r);
      let json: unknown;
      try {
        json = result.body.trim() && !result.truncated ? JSON.parse(result.body) : undefined;
      } catch {
        json = undefined;
      }
      this.runs.update((m) => ({ ...m, [r.id]: { loading: false, result, json } }));
    } catch (e) {
      this.runs.update((m) => ({ ...m, [r.id]: { loading: false, error: e instanceof Error ? e.message : errorMessage(e) } }));
    }
  }

  protected closeRun(id: string) {
    this.runs.update((m) => {
      const next = { ...m };
      delete next[id];
      return next;
    });
  }

  protected open(r: ConsoleRequest) {
    this.cs.restore(r, this.tab() === 'saved');
    this.closed.emit();
    this.router.navigate([this.docs.linkBase(), 'reference', r.pageSlug]);
  }

  protected async copyN8n(r: ConsoleRequest) {
    const auth = this.cs.authParts(true);
    const json = toN8nWorkflow(
      { method: r.method, url: this.cs.baseUrl() + r.path, query: [...auth.query, ...r.query], headers: [...auth.headers, ...r.headers], body: r.body, contentType: r.contentType },
      { name: r.name, auth: this.cs.auth(), mode: 'credential' },
    );
    if (await copyText(json)) this.toast.show('Nó do n8n copiado. Cole no canvas do n8n com Ctrl+V (⌘V no Mac).');
  }

  protected async copyBody(res: TryItResult) {
    if (await copyText(prettyJson(res.body))) this.toast.show('Resposta copiada.');
  }

  protected saveFromHistory(r: ConsoleRequest) {
    this.menu.set(null);
    const rest = r as HistoryEntry;
    const clean = { name: rest.name, pageSlug: rest.pageSlug, pageTitle: rest.pageTitle, method: rest.method, path: rest.path, query: rest.query, headers: rest.headers, body: rest.body, contentType: rest.contentType, form: rest.form };
    this.cs.save(clean);
    this.tab.set('saved');
    this.toast.show(`"${clean.name}" salva.`);
  }

  protected startRename(r: ConsoleRequest) {
    this.menu.set(null);
    this.renameValue = r.name;
    this.renaming.set(r.id);
  }

  protected confirmRename(r: ConsoleRequest) {
    if (this.renaming() !== r.id) return;
    this.cs.renameSaved(r.id, this.renameValue);
    this.renaming.set(null);
  }

  protected clearHistory() {
    if (confirm('Limpar todo o histórico de requisições desta documentação?')) this.cs.clearHistory();
  }

  protected exportPostman() {
    const p = this.docs.project();
    const text = postmanCollection({
      name: `${p?.name ?? 'API'} · requisições salvas`,
      baseUrl: this.cs.baseUrl(),
      auth: this.cs.auth(),
      items: this.cs.saved().map((r) => ({ name: r.name, method: r.method, path: r.path, query: r.query, headers: r.headers, body: r.body, contentType: r.contentType })),
    });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([text], { type: 'application/json' }));
    a.download = `${this.docs.slug()}-salvas.postman_collection.json`;
    a.click();
    URL.revokeObjectURL(a.href);
    this.toast.show('Coleção baixada. No Postman: Import > arraste o arquivo.');
  }
}
