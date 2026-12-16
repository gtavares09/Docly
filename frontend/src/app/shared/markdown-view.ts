import { ChangeDetectionStrategy, Component, ElementRef, computed, effect, inject, input, output } from '@angular/core';
import { DomSanitizer } from '@angular/platform-browser';
import { Router } from '@angular/router';
import { copyText } from '../core/ui.service';
import { TocItem, renderMarkdown } from './markdown';

/**
 * Renderiza markdown (GFM + callouts + abas de código) e cuida das interações:
 * copiar código, trocar abas, âncoras e links internos da documentação.
 */
@Component({
  selector: 'app-markdown',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: '',
  host: {
    class: 'prose',
    '[innerHTML]': 'html()',
    '(click)': 'onClick($event)',
  },
})
export class MarkdownView {
  private sanitizer = inject(DomSanitizer);
  private router = inject(Router);
  private el = inject<ElementRef<HTMLElement>>(ElementRef);

  readonly content = input<string>('');
  /** Prefixo para links internos (ex.: /docs/meu-projeto). */
  readonly linkBase = input<string>('');
  readonly toc = output<TocItem[]>();

  private readonly rendered = computed(() => renderMarkdown(this.content()));
  // HTML já sanitizado pelo DOMPurify em renderMarkdown.
  protected readonly html = computed(() => this.sanitizer.bypassSecurityTrustHtml(this.rendered().html));

  constructor() {
    effect(() => this.toc.emit(this.rendered().toc));
  }

  protected async onClick(ev: MouseEvent) {
    const target = ev.target as HTMLElement;

    const copyBtn = target.closest<HTMLButtonElement>('[data-copy]');
    if (copyBtn) {
      const block = copyBtn.closest('.code-block');
      const pane = block?.querySelector<HTMLElement>('.code-pane:not([hidden])');
      if (pane && (await copyText(pane.innerText))) {
        copyBtn.textContent = 'Copiado';
        setTimeout(() => (copyBtn.textContent = 'Copiar'), 1500);
      }
      return;
    }

    const tab = target.closest<HTMLButtonElement>('[data-tab]');
    if (tab) {
      const block = tab.closest('.code-block');
      const id = tab.dataset['tab'];
      block?.querySelectorAll<HTMLElement>('[data-tab]').forEach((b) => b.classList.toggle('active', b === tab));
      block?.querySelectorAll<HTMLElement>('[data-pane]').forEach((p) => (p.hidden = p.dataset['pane'] !== id));
      return;
    }

    const mdTab = target.closest<HTMLButtonElement>('[data-mdtab]');
    if (mdTab) {
      const group = mdTab.closest('.md-tabs');
      const id = mdTab.dataset['mdtab'];
      group?.querySelectorAll<HTMLElement>(':scope > .md-tabs-head > [data-mdtab]').forEach((b) => b.classList.toggle('active', b === mdTab));
      group?.querySelectorAll<HTMLElement>(':scope > [data-mdpane]').forEach((p) => (p.hidden = p.dataset['mdpane'] !== id));
      return;
    }

    const link = target.closest<HTMLAnchorElement>('a[href]');
    if (!link || ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.button !== 0) return;
    const href = link.getAttribute('href') || '';
    if (href.startsWith('#')) {
      ev.preventDefault();
      const el = this.el.nativeElement.querySelector(`[id="${CSS.escape(decodeURIComponent(href.slice(1)))}"]`);
      el?.scrollIntoView({ behavior: 'smooth', block: 'start' });
      history.replaceState(null, '', location.pathname + location.search + href);
      return;
    }
    // Links relativos à documentação: /guides/x, /reference/y, /changelog
    if (/^\/(guides|reference|changelog)(\/|$|#)/.test(href) && this.linkBase()) {
      ev.preventDefault();
      this.router.navigateByUrl(this.linkBase() + href);
      return;
    }
    if (href.startsWith('/') && !href.startsWith('//') && !href.startsWith('/api') && !href.startsWith('/uploads')) {
      ev.preventDefault();
      this.router.navigateByUrl(href);
    }
  }
}
