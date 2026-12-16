import { ChangeDetectionStrategy, Component, computed, inject, input, signal } from '@angular/core';
import { PublicPage } from '../../core/models';
import { ToastService, copyText } from '../../core/ui.service';
import { Icon } from '../../shared/icon';
import { DocsStore } from './docs-store';

/** Menu "Copiar página": markdown e atalhos para abrir a página em assistentes de IA. */
@Component({
  selector: 'app-page-actions',
  imports: [Icon],
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { class: 'page-actions', '(document:click)': 'open.set(false)' },
  template: `
    <div class="split-btn">
      <button class="btn btn-sm" (click)="copyMarkdown(); $event.stopPropagation()">
        <app-icon [name]="copied() ? 'check' : 'copy'" [size]="13" /> {{ copied() ? 'Copiado' : 'Copiar página' }}
      </button>
      <button class="btn btn-sm btn-icon" (click)="open.set(!open()); $event.stopPropagation()" aria-label="Mais opções da página" [attr.aria-expanded]="open()">
        <app-icon name="chevron-down" [size]="13" />
      </button>
    </div>
    @if (open()) {
      <div class="menu right" (click)="$event.stopPropagation()">
        <button (click)="copyMarkdown()"><app-icon name="copy" [size]="14" /> Copiar como Markdown</button>
        <a [href]="mdUrl()" target="_blank" rel="noopener"><app-icon name="file" [size]="14" /> Ver como Markdown</a>
        <a [href]="chatgptUrl()" target="_blank" rel="noopener"><app-icon name="message" [size]="14" /> Abrir no ChatGPT</a>
        <a [href]="claudeUrl()" target="_blank" rel="noopener"><app-icon name="sparkles" [size]="14" /> Abrir no Claude</a>
      </div>
    }
  `,
})
export class PageActions {
  private store = inject(DocsStore);
  private toast = inject(ToastService);
  readonly page = input.required<PublicPage>();
  protected readonly open = signal(false);
  protected readonly copied = signal(false);

  protected readonly mdUrl = computed(() => {
    const p = this.page();
    const v = this.store.versionParam();
    return `${location.origin}/api/public/projects/${this.store.slug()}/${p.section}/${p.slug}/markdown${v ? `?version=${v}` : ''}`;
  });
  private readonly prompt = computed(
    () => `Leia ${this.mdUrl()} e me ajude a entender e usar esta página da documentação de ${this.store.project()?.name ?? 'API'}.`,
  );
  protected readonly chatgptUrl = computed(() => `https://chatgpt.com/?hints=search&q=${encodeURIComponent(this.prompt())}`);
  protected readonly claudeUrl = computed(() => `https://claude.ai/new?q=${encodeURIComponent(this.prompt())}`);

  protected async copyMarkdown() {
    this.open.set(false);
    try {
      const res = await fetch(this.mdUrl());
      if (!res.ok) throw new Error();
      if (await copyText(await res.text())) {
        this.copied.set(true);
        setTimeout(() => this.copied.set(false), 1500);
      }
    } catch {
      this.toast.error('Não foi possível copiar a página.');
    }
  }
}
