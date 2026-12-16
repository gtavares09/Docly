import { ChangeDetectionStrategy, Component, DestroyRef, ElementRef, afterNextRender, inject, output, signal, viewChild } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { askDocs } from '../../core/api.service';
import { AskSource } from '../../core/models';
import { Icon } from '../../shared/icon';
import { MarkdownView } from '../../shared/markdown-view';
import { DocsStore, METHOD_SHORT } from './docs-store';

interface ChatMessage {
  role: 'user' | 'assistant';
  content: string;
  sources?: AskSource[];
  error?: string;
  streaming?: boolean;
}

@Component({
  selector: 'app-ask-panel',
  imports: [FormsModule, RouterLink, Icon, MarkdownView],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="ask-backdrop" (mousedown)="closed.emit()"></div>
    <aside class="ask-panel" role="dialog" aria-label="Perguntar à documentação" (keydown.escape)="closed.emit()">
      <header class="ask-head">
        <app-icon name="sparkles" [size]="16" />
        <div class="ask-head-text">
          <strong>Perguntar à IA</strong>
          <span class="faint">Respostas baseadas na documentação do {{ store.project()?.name }}</span>
        </div>
        @if (messages().length) {
          <button class="btn btn-ghost btn-sm" (click)="reset()" title="Nova conversa"><app-icon name="refresh" [size]="14" /></button>
        }
        <button class="btn btn-ghost btn-icon btn-sm" (click)="closed.emit()" aria-label="Fechar"><app-icon name="x" [size]="16" /></button>
      </header>

      <div class="ask-body" #body>
        @if (!messages().length) {
          <div class="ask-empty">
            <p>Pergunte qualquer coisa sobre esta API. A resposta cita as páginas usadas.</p>
            <div class="ask-suggestions">
              @for (s of suggestions; track s) {
                <button (click)="send(s)">{{ s }}</button>
              }
            </div>
          </div>
        }
        @for (m of messages(); track $index) {
          @if (m.role === 'user') {
            <div class="ask-msg user">{{ m.content }}</div>
          } @else {
            <div class="ask-msg assistant">
              @if (m.content) {
                <app-markdown [content]="m.content" [linkBase]="store.linkBase()" />
              } @else if (m.streaming) {
                <span class="ask-typing"><span></span><span></span><span></span></span>
              }
              @if (m.error) {
                <p class="ask-error">{{ m.error }}</p>
              }
              @if (!m.streaming && m.sources?.length) {
                <div class="ask-sources">
                  <span class="faint">Páginas relacionadas</span>
                  @for (s of m.sources; track s.url) {
                    <a [routerLink]="s.url" (click)="closed.emit()">
                      @if (s.kind === 'endpoint') {
                        <span class="method {{ s.method }}">{{ short[s.method] }}</span>
                      } @else {
                        <app-icon name="file" [size]="13" />
                      }
                      {{ s.title }}
                    </a>
                  }
                </div>
              }
            </div>
          }
        }
      </div>

      <form class="ask-input" (ngSubmit)="send()">
        <textarea
          #input
          name="q"
          rows="2"
          [(ngModel)]="question"
          (keydown)="onKey($event)"
          placeholder="Ex.: como crio um cliente com endereço?"
          aria-label="Sua pergunta"
          [disabled]="busy()"
        ></textarea>
        @if (busy()) {
          <button type="button" class="btn btn-sm" (click)="stop()">Parar</button>
        } @else {
          <button type="submit" class="btn btn-primary btn-sm" [disabled]="!question.trim()"><app-icon name="send" [size]="13" /> Enviar</button>
        }
      </form>
      <p class="ask-disclaimer faint">Gerado por IA. Confira os detalhes nas páginas citadas antes de usar em produção.</p>
    </aside>
  `,
})
export class AskPanel {
  protected store = inject(DocsStore);
  readonly closed = output<void>();

  protected readonly short = METHOD_SHORT;
  protected readonly messages = signal<ChatMessage[]>([]);
  protected readonly busy = signal(false);
  protected question = '';
  protected readonly suggestions = ['Como faço a autenticação?', 'Qual é o limite de requisições?', 'Como paginar resultados de listagem?'];
  private readonly input = viewChild<ElementRef<HTMLTextAreaElement>>('input');
  private readonly body = viewChild<ElementRef<HTMLElement>>('body');
  private controller: AbortController | null = null;

  constructor() {
    afterNextRender(() => {
      const seed = this.store.askSeed();
      if (seed) {
        this.store.askSeed.set('');
        this.send(seed);
      } else {
        this.input()?.nativeElement.focus();
      }
    });
    inject(DestroyRef).onDestroy(() => this.controller?.abort());
  }

  protected onKey(ev: KeyboardEvent) {
    if (ev.key === 'Enter' && !ev.shiftKey) {
      ev.preventDefault();
      this.send();
    }
  }

  protected reset() {
    this.stop();
    this.messages.set([]);
  }

  protected stop() {
    this.controller?.abort();
    this.controller = null;
    this.busy.set(false);
    this.updateLast((m) => ({ ...m, streaming: false }));
  }

  private updateLast(fn: (m: ChatMessage) => ChatMessage) {
    this.messages.update((list) => (list.length ? [...list.slice(0, -1), fn(list[list.length - 1])] : list));
    queueMicrotask(() => {
      const el = this.body()?.nativeElement;
      if (el) el.scrollTop = el.scrollHeight;
    });
  }

  protected async send(text?: string) {
    const q = (text ?? this.question).trim();
    if (!q || this.busy()) return;
    this.question = '';
    const history = this.messages()
      .filter((m) => m.content && !m.error)
      .map((m) => ({ role: m.role, content: m.content }));
    this.messages.update((list) => [...list, { role: 'user', content: q }, { role: 'assistant', content: '', streaming: true }]);
    this.busy.set(true);
    this.controller = new AbortController();
    let sources: AskSource[] = [];
    await askDocs(
      this.store.slug(),
      { question: q, history, version: this.store.versionParam() },
      {
        sources: (list) => (sources = list),
        delta: (t) => this.updateLast((m) => ({ ...m, content: m.content + t })),
        reset: () => this.updateLast((m) => ({ ...m, content: '' })),
        error: (message) => this.updateLast((m) => ({ ...m, error: message })),
        done: () => undefined,
      },
      this.controller.signal,
    );
    this.updateLast((m) => ({ ...m, streaming: false, sources }));
    this.busy.set(false);
    this.controller = null;
    this.input()?.nativeElement.focus();
  }
}
