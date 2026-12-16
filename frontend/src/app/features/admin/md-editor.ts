import { ChangeDetectionStrategy, Component, ElementRef, inject, input, model, signal, viewChild } from '@angular/core';
import { ApiService, errorMessage } from '../../core/api.service';
import { ToastService } from '../../core/ui.service';
import { Icon } from '../../shared/icon';
import { MarkdownView } from '../../shared/markdown-view';

type View = 'write' | 'split' | 'preview';

@Component({
  selector: 'app-md-editor',
  imports: [Icon, MarkdownView],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="md-editor" [class.view-split]="view() === 'split'" [class.view-preview]="view() === 'preview'">
      <div class="md-toolbar">
        <button type="button" (click)="block('## ')" title="Título (H2)"><app-icon name="heading" [size]="15" /></button>
        <button type="button" (click)="wrap('**', '**', 'texto')" title="Negrito (⌘B)"><app-icon name="bold" [size]="15" /></button>
        <button type="button" (click)="wrap('_', '_', 'texto')" title="Itálico (⌘I)"><app-icon name="italic" [size]="15" /></button>
        <button type="button" (click)="wrap('\`', '\`', 'código')" title="Código"><app-icon name="code" [size]="15" /></button>
        <button type="button" (click)="wrap('[', '](https://)', 'link')" title="Link"><app-icon name="link" [size]="15" /></button>
        <button type="button" (click)="block('- ')" title="Lista"><app-icon name="list" [size]="15" /></button>
        <span class="md-sep"></span>
        <button type="button" (click)="insert(tableSnippet)" title="Tabela"><app-icon name="table" [size]="15" /></button>
        <button type="button" (click)="insert(codeSnippet)" title="Bloco de código"><app-icon name="terminal" [size]="15" /></button>
        <div class="menu-wrap">
          <button type="button" (click)="calloutMenu.set(!calloutMenu())" title="Destaque (callout)"><app-icon name="info" [size]="15" /> <app-icon name="chevron-down" [size]="11" /></button>
          @if (calloutMenu()) {
            <div class="menu">
              <button type="button" (click)="callout('NOTE', 'Observação')"><app-icon name="info" [size]="14" /> Observação</button>
              <button type="button" (click)="callout('TIP', 'Dica')"><app-icon name="bulb" [size]="14" /> Dica</button>
              <button type="button" (click)="callout('WARNING', 'Atenção')"><app-icon name="alert" [size]="14" /> Atenção</button>
              <button type="button" (click)="callout('DANGER', 'Perigo')"><app-icon name="octagon" [size]="14" /> Perigo</button>
            </div>
          }
        </div>
        <div class="menu-wrap">
          <button type="button" (click)="componentMenu.set(!componentMenu())" title="Inserir componente"><app-icon name="layout" [size]="15" /> <app-icon name="chevron-down" [size]="11" /></button>
          @if (componentMenu()) {
            <div class="menu">
              <button type="button" (click)="component('steps')"><app-icon name="list" [size]="14" /> Passo a passo</button>
              <button type="button" (click)="component('cards')"><app-icon name="layout" [size]="14" /> Cards de atalho</button>
              <button type="button" (click)="component('tabs')"><app-icon name="columns" [size]="14" /> Abas</button>
              <button type="button" (click)="component('accordion')"><app-icon name="chevron-down" [size]="14" /> Pergunta recolhível</button>
            </div>
          }
        </div>
        <label class="md-upload" title="Enviar imagem">
          <app-icon name="image" [size]="15" />
          <input type="file" accept="image/*" (change)="upload($event)" hidden />
        </label>
        <span class="spacer"></span>
        <div class="segmented">
          <button type="button" [class.active]="view() === 'write'" (click)="view.set('write')">Editar</button>
          <button type="button" [class.active]="view() === 'split'" (click)="view.set('split')">Lado a lado</button>
          <button type="button" [class.active]="view() === 'preview'" (click)="view.set('preview')">Prévia</button>
        </div>
      </div>
      <div class="md-panes">
        <textarea
          #ta
          class="md-input"
          [value]="value()"
          (input)="value.set(ta.value)"
          (keydown)="onKey($event)"
          [placeholder]="placeholder()"
          spellcheck="true"
          aria-label="Conteúdo em markdown"
        ></textarea>
        <div class="md-preview">
          @if (value().trim()) {
            <app-markdown [content]="value()" />
          } @else {
            <p class="faint">A prévia aparece aqui.</p>
          }
        </div>
      </div>
      <div class="md-foot faint">
        Markdown com tabelas, callouts (<code>&gt; [!TIP]</code>), componentes (<code>:::steps</code>, <code>:::cards</code>, <code>:::tabs</code>, <code>:::accordion</code>) e abas de código.
      </div>
    </div>
  `,
})
export class MdEditor {
  private api = inject(ApiService);
  private toast = inject(ToastService);

  readonly value = model('');
  readonly placeholder = input('Escreva em markdown…');
  protected readonly view = signal<View>('split');
  protected readonly calloutMenu = signal(false);
  protected readonly componentMenu = signal(false);
  private readonly ta = viewChild.required<ElementRef<HTMLTextAreaElement>>('ta');

  protected readonly tableSnippet = '\n| Campo | Tipo | Descrição |\n| --- | --- | --- |\n| `id` | integer | Identificador |\n';
  protected readonly codeSnippet = '\n```bash cURL\ncurl https://api.exemplo.com/v1/recurso\n```\n```javascript Node.js\nconst res = await fetch("https://api.exemplo.com/v1/recurso");\n```\n';

  private apply(next: string, selStart: number, selEnd: number) {
    const el = this.ta().nativeElement;
    this.value.set(next);
    el.value = next;
    el.focus();
    el.setSelectionRange(selStart, selEnd);
  }

  protected wrap(before: string, after: string, fallback: string) {
    const el = this.ta().nativeElement;
    const { selectionStart: s, selectionEnd: e, value } = el;
    const selected = value.slice(s, e) || fallback;
    const next = value.slice(0, s) + before + selected + after + value.slice(e);
    this.apply(next, s + before.length, s + before.length + selected.length);
  }

  protected block(prefix: string) {
    const el = this.ta().nativeElement;
    const { selectionStart: s, value } = el;
    const lineStart = value.lastIndexOf('\n', s - 1) + 1;
    const next = value.slice(0, lineStart) + prefix + value.slice(lineStart);
    this.apply(next, s + prefix.length, s + prefix.length);
  }

  protected insert(text: string) {
    const el = this.ta().nativeElement;
    const { selectionStart: s, selectionEnd: e, value } = el;
    const next = value.slice(0, s) + text + value.slice(e);
    this.apply(next, s + text.length, s + text.length);
  }

  protected callout(kind: string, title: string) {
    this.calloutMenu.set(false);
    this.insert(`\n> [!${kind}] ${title}\n> Escreva a mensagem aqui.\n`);
  }

  protected component(kind: 'steps' | 'cards' | 'tabs' | 'accordion') {
    this.componentMenu.set(false);
    const snippets = {
      steps: '\n:::steps\n### Primeiro passo\nExplique o que fazer.\n\n### Segundo passo\nExplique o próximo passo.\n:::\n',
      cards: '\n:::cards\n- [Título do atalho](/guides/slug-da-pagina) Descrição curta.\n- [Outro atalho](/reference/slug-do-endpoint) Descrição curta.\n:::\n',
      tabs: '\n:::tabs\n@tab Node.js\nConteúdo da primeira aba.\n@tab Python\nConteúdo da segunda aba.\n:::\n',
      accordion: '\n:::accordion Pergunta frequente?\nResposta.\n:::\n',
    };
    this.insert(snippets[kind]);
  }

  protected onKey(ev: KeyboardEvent) {
    const mod = ev.metaKey || ev.ctrlKey;
    if (mod && ev.key.toLowerCase() === 'b') {
      ev.preventDefault();
      this.wrap('**', '**', 'texto');
    } else if (mod && ev.key.toLowerCase() === 'i') {
      ev.preventDefault();
      this.wrap('_', '_', 'texto');
    } else if (ev.key === 'Tab' && !ev.shiftKey) {
      ev.preventDefault();
      this.insert('  ');
    }
  }

  protected async upload(ev: Event) {
    const input = ev.target as HTMLInputElement;
    const file = input.files?.[0];
    input.value = '';
    if (!file) return;
    try {
      const res = await this.api.upload(file);
      this.insert(`\n![${file.name}](${res.url})\n`);
    } catch (e) {
      this.toast.error(errorMessage(e, 'Falha ao enviar a imagem.'));
    }
  }
}
