import { ChangeDetectionStrategy, Component, ElementRef, afterNextRender, inject, output, signal, viewChild } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { ApiService } from '../../core/api.service';
import { SearchHit } from '../../core/models';
import { Icon } from '../../shared/icon';
import { DocsStore, METHOD_SHORT } from './docs-store';

@Component({
  selector: 'app-search-dialog',
  imports: [FormsModule, Icon],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="overlay" (mousedown)="onBackdrop($event)">
      <div class="modal search-modal" role="dialog" aria-label="Buscar na documentação" (keydown)="onKey($event)">
        <div class="search-input-row">
          <app-icon name="search" [size]="18" />
          <input
            #input
            class="search-input"
            placeholder="Buscar guias e endpoints…"
            [ngModel]="query()"
            (ngModelChange)="onQuery($event)"
            aria-label="Termo de busca"
            autocomplete="off"
            spellcheck="false"
          />
          @if (loading()) {
            <span class="spinner faint"></span>
          }
          <kbd>Esc</kbd>
        </div>

        <div class="search-results" role="listbox">
          @if (!query().trim()) {
            <p class="search-hint">Digite para buscar por título, conteúdo ou caminho do endpoint (ex.: <code>/customers</code>).</p>
          } @else if (!loading() && !hits().length) {
            <p class="search-hint">Nada encontrado para “{{ query() }}”. Tente outro termo{{ aiEnabled() ? ' ou pergunte à IA' : '' }}.</p>
          }
          @if (aiEnabled() && query().trim()) {
            <button class="search-hit ask-hit" role="option" [class.active]="active() === -1" (mouseenter)="active.set(-1)" (click)="askAi()">
              <span class="hit-icon"><app-icon name="sparkles" [size]="16" /></span>
              <span class="hit-body">
                <span class="hit-title">Perguntar à IA: “{{ query() }}”</span>
                <span class="hit-meta">Resposta escrita a partir desta documentação</span>
              </span>
              <app-icon name="enter" [size]="14" class="hit-enter" />
            </button>
          }
          @for (h of hits(); track h.section + h.slug; let i = $index) {
            <button class="search-hit" role="option" [class.active]="i === active()" [attr.aria-selected]="i === active()" (mouseenter)="active.set(i)" (click)="go(h)">
              <span class="hit-icon">
                @if (h.kind === 'endpoint') {
                  <span class="method {{ h.method }}">{{ short[h.method] }}</span>
                } @else {
                  <app-icon name="file" [size]="16" />
                }
              </span>
              <span class="hit-body">
                <span class="hit-title">{{ h.title }}</span>
                <span class="hit-meta">
                  {{ h.section === 'reference' ? 'Referência' : 'Guias' }} / {{ h.category }}
                  @if (h.kind === 'endpoint') {
                    <code>{{ h.path }}</code>
                  }
                </span>
                @if (h.snippet) {
                  <span class="hit-snippet">{{ h.snippet }}</span>
                }
              </span>
              <app-icon name="enter" [size]="14" class="hit-enter" />
            </button>
          }
        </div>
        <div class="search-foot"><kbd>↑</kbd><kbd>↓</kbd> navegar <kbd>Enter</kbd> abrir</div>
      </div>
    </div>
  `,
})
export class SearchDialog {
  private api = inject(ApiService);
  private store = inject(DocsStore);
  private router = inject(Router);
  readonly closed = output<void>();
  readonly ask = output<string>();

  protected readonly short = METHOD_SHORT;
  protected readonly query = signal('');
  protected readonly hits = signal<SearchHit[]>([]);
  protected readonly loading = signal(false);
  protected readonly active = signal(0);
  private readonly input = viewChild<ElementRef<HTMLInputElement>>('input');
  private timer?: ReturnType<typeof setTimeout>;
  private trackTimer?: ReturnType<typeof setTimeout>;
  protected readonly aiEnabled = () => !!this.store.project()?.ai_enabled;
  private seq = 0;

  constructor() {
    afterNextRender(() => this.input()?.nativeElement.focus());
  }

  protected onQuery(q: string) {
    this.query.set(q);
    clearTimeout(this.timer);
    if (!q.trim()) {
      this.hits.set([]);
      return;
    }
    this.timer = setTimeout(() => this.run(q), 140);
    // Registra a busca só quando a pessoa para de digitar (para o relatório de buscas sem resultado).
    clearTimeout(this.trackTimer);
    this.trackTimer = setTimeout(() => {
      if (q.trim().length >= 2) this.api.search(this.store.slug(), q.trim(), this.store.versionParam(), true).catch(() => undefined);
    }, 1200);
  }

  protected askAi() {
    this.ask.emit(this.query().trim());
  }

  private async run(q: string) {
    const id = ++this.seq;
    this.loading.set(true);
    try {
      const hits = await this.api.search(this.store.slug(), q.trim(), this.store.versionParam());
      if (id === this.seq) {
        this.hits.set(hits);
        this.active.set(0);
      }
    } catch {
      if (id === this.seq) this.hits.set([]);
    } finally {
      if (id === this.seq) this.loading.set(false);
    }
  }

  protected onKey(ev: KeyboardEvent) {
    const n = this.hits().length;
    if (ev.key === 'Escape') {
      ev.preventDefault();
      this.closed.emit();
    } else if (ev.key === 'ArrowDown' && (n || this.aiEnabled())) {
      ev.preventDefault();
      const min = this.aiEnabled() && this.query().trim() ? -1 : 0;
      this.active.set(this.active() + 1 >= n ? min : this.active() + 1);
    } else if (ev.key === 'ArrowUp' && (n || this.aiEnabled())) {
      ev.preventDefault();
      const min = this.aiEnabled() && this.query().trim() ? -1 : 0;
      this.active.set(this.active() - 1 < min ? n - 1 : this.active() - 1);
    } else if (ev.key === 'Enter') {
      ev.preventDefault();
      if (this.active() === -1 && this.aiEnabled()) this.askAi();
      else if (n) this.go(this.hits()[Math.max(0, this.active())]);
    }
  }

  protected onBackdrop(ev: MouseEvent) {
    if (ev.target === ev.currentTarget) this.closed.emit();
  }

  protected go(h: SearchHit) {
    this.router.navigate([this.store.linkBase(), h.section, h.slug]);
    this.closed.emit();
  }
}
