import { ChangeDetectionStrategy, Component, DestroyRef, effect, inject, input, signal, untracked } from '@angular/core';
import { Meta } from '@angular/platform-browser';
import { ApiService, errorMessage } from '../../core/api.service';
import { PublicPage, Section, TreePage } from '../../core/models';
import { TocItem } from '../../shared/markdown';
import { MarkdownView } from '../../shared/markdown-view';
import { ConsoleStore } from './console-store';
import { DocsStore } from './docs-store';
import { EndpointView } from './endpoint-view';
import { PageActions } from './page-actions';
import { PageFooter } from './page-footer';

@Component({
  selector: 'app-docs-page',
  imports: [MarkdownView, PageFooter, EndpointView, PageActions],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <!-- Carregando outra página: o que já se sabe pela barra lateral (pasta, título, método e rota) aparece
         na hora; só o resto da página fica como esqueleto, que surge com um pequeno atraso para não piscar. -->
    @if (loading() && target(); as t) {
      @if (t.page.kind === 'endpoint') {
        <div class="ep-layout page-pending" aria-busy="true">
          <article class="ep-main">
            <div class="doc-head-row">
              <p class="doc-crumb">{{ t.category }}</p>
              <span class="pending-label"><span class="spinner"></span> Carregando…</span>
            </div>
            <h1 class="doc-title">{{ t.page.title }}</h1>
            <div class="request-line {{ t.page.method }}">
              <span class="method lg solid {{ t.page.method }}">{{ t.page.method }}</span>
              <code class="rl-url">
                <span class="rl-base">{{ baseUrl() }}</span
                ><span class="rl-path">
                  @for (seg of pathSegments(t.page.path); track $index) {
                    @if (seg.param) {
                      <span class="rl-param">{{ seg.text }}</span>
                    } @else {
                      {{ seg.text }}
                    }
                  }
                </span>
              </code>
              <span class="rl-copy" aria-hidden="true"></span>
            </div>
            <div class="pending-body">
              <div class="skeleton" style="height:14px;width:62%;margin-top:30px"></div>
              <div class="skeleton" style="height:12px;width:140px;margin-top:34px"></div>
              <div class="skeleton pending-box"></div>
              <div class="skeleton" style="height:12px;width:110px;margin-top:30px"></div>
              <div class="skeleton pending-box short"></div>
            </div>
          </article>
          <aside class="ep-side">
            <div class="pending-body side-sticky">
              <div class="skeleton pending-console"></div>
            </div>
          </aside>
        </div>
      } @else {
        <div class="doc-layout page-pending" aria-busy="true">
          <article class="doc-article">
            <div class="doc-head-row">
              <p class="doc-crumb">{{ t.category }}</p>
              <span class="pending-label"><span class="spinner"></span> Carregando…</span>
            </div>
            <h1 class="doc-title">{{ t.page.title }}</h1>
            <div class="pending-body">
              <div class="skeleton" style="height:14px;width:90%;margin-top:28px"></div>
              <div class="skeleton" style="height:14px;width:80%;margin-top:10px"></div>
              <div class="skeleton" style="height:14px;width:85%;margin-top:10px"></div>
              <div class="skeleton" style="height:14px;width:55%;margin-top:10px"></div>
            </div>
          </article>
        </div>
      }
    } @else if (loading() && !page()) {
      <div class="doc-layout">
        <article class="doc-article">
          <div class="skeleton" style="height:14px;width:120px"></div>
          <div class="skeleton" style="height:34px;width:60%;margin-top:14px"></div>
          <div class="skeleton" style="height:14px;width:90%;margin-top:28px"></div>
          <div class="skeleton" style="height:14px;width:80%;margin-top:10px"></div>
          <div class="skeleton" style="height:14px;width:85%;margin-top:10px"></div>
        </article>
      </div>
    } @else if (error()) {
      <div class="doc-empty">
        <div class="empty">
          <h3>{{ error() }}</h3>
          <p>A página pode ter sido renomeada ou removida. Use a busca para encontrá-la.</p>
          <button class="btn" (click)="store.searchOpen.set(true)">Buscar na documentação</button>
        </div>
      </div>
    } @else if (page(); as p) {
      @if (p.kind === 'endpoint') {
        @for (key of [p.id]; track key) {
          <app-endpoint-view [page]="p" />
        }
      } @else {
        <div class="doc-layout" [class.has-toc]="toc().length > 1">
          <article class="doc-article">
            <div class="doc-head-row">
              <p class="doc-crumb">{{ p.category }}</p>
              <app-page-actions [page]="p" />
            </div>
            <h1 class="doc-title">{{ p.title }}</h1>
            @if (p.excerpt) {
              <p class="doc-excerpt">{{ p.excerpt }}</p>
            }
            <app-markdown class="doc-content" [content]="p.content" [linkBase]="store.linkBase()" (toc)="toc.set($event)" />
            @for (key of [p.id]; track key) {
              <app-page-footer [page]="p" />
            }
          </article>
          @if (toc().length > 1) {
            <aside class="doc-toc" aria-label="Nesta página">
              <p class="toc-title">Nesta página</p>
              <ul>
                @for (t of toc(); track t.id) {
                  <li [class.sub]="t.level === 3">
                    <a [href]="'#' + t.id" [class.active]="activeId() === t.id" (click)="jump($event, t.id)">{{ t.text }}</a>
                  </li>
                }
              </ul>
            </aside>
          }
        </div>
      }
    }
  `,
})
export class DocsPage {
  private api = inject(ApiService);
  private meta = inject(Meta);
  protected store = inject(DocsStore);
  private cs = inject(ConsoleStore);

  readonly section = input.required<Section>();
  readonly pageSlug = input.required<string>();

  protected readonly page = signal<PublicPage | null>(null);
  protected readonly loading = signal(true);
  protected readonly error = signal('');
  protected readonly toc = signal<TocItem[]>([]);
  protected readonly activeId = signal('');
  /** Página que está sendo aberta, como está na barra lateral (null se não está lá). */
  protected readonly target = signal<{ page: TreePage; category: string } | null>(null);
  protected readonly baseUrl = this.cs.baseUrl;
  private observer?: IntersectionObserver;
  /** Conta os carregamentos: se o leitor clica em outra página antes da resposta, a resposta antiga é ignorada. */
  private requestId = 0;

  constructor() {
    effect(() => {
      const slug = this.store.slug();
      const version = this.store.requestedVersion();
      const section = this.section();
      const pageSlug = this.pageSlug();
      if (!slug) return;
      untracked(() => this.load(slug, version, section, pageSlug));
    });
    effect(() => {
      const items = this.toc();
      untracked(() => this.watchHeadings(items));
    });
    inject(DestroyRef).onDestroy(() => {
      this.observer?.disconnect();
      this.store.loadingPage.set(null);
    });
  }

  protected pathSegments(path: string) {
    return (path || '/').split(/(\{[^}]+\})/).filter(Boolean).map((text) => ({ text, param: text.startsWith('{') && text.endsWith('}') }));
  }

  private async load(slug: string, version: string | null, section: Section, pageSlug: string) {
    if (section !== 'guides' && section !== 'reference') {
      this.error.set('Página não encontrada');
      this.loading.set(false);
      return;
    }
    const id = ++this.requestId;
    const key = `${section}/${pageSlug}`;
    const current = this.page();
    const same = current?.section === section && current.slug === pageSlug;
    // Mesma página (troca de versão, pré-visualização): fica na tela até a nova chegar.
    this.target.set(same ? null : this.store.findPage(section, pageSlug));
    this.loading.set(true);
    this.error.set('');
    this.store.loadingPage.set(key);
    if (!same && !location.hash) window.scrollTo({ top: 0 });
    try {
      const page = await this.api.publicPage(slug, section, pageSlug, version, this.store.preview());
      if (id !== this.requestId) return;
      if (page.kind !== 'doc') this.toc.set([]);
      this.page.set(page);
      this.setMeta(page);
      if (location.hash) setTimeout(() => document.getElementById(decodeURIComponent(location.hash.slice(1)))?.scrollIntoView(), 60);
    } catch (e) {
      if (id !== this.requestId) return;
      this.page.set(null);
      this.error.set(errorMessage(e, 'Página não encontrada'));
    } finally {
      if (id === this.requestId) {
        this.loading.set(false);
        if (this.store.loadingPage() === key) this.store.loadingPage.set(null);
      }
    }
  }

  private setMeta(page: PublicPage) {
    const project = this.store.project()?.name ?? 'Documentação';
    const title = `${page.title} · ${project}`;
    const text = (page.excerpt || page.content || '').replace(/[#>*_`\[\]()|:-]+/g, ' ').replace(/\s+/g, ' ').trim();
    const description = text.slice(0, 160) || `Documentação da API ${project}.`;
    document.title = title;
    this.meta.updateTag({ name: 'description', content: description });
    this.meta.updateTag({ property: 'og:title', content: title });
    this.meta.updateTag({ property: 'og:description', content: description });
    this.meta.updateTag({ property: 'og:type', content: 'article' });
  }

  private watchHeadings(items: TocItem[]) {
    this.observer?.disconnect();
    if (!items.length) return;
    setTimeout(() => {
      this.observer = new IntersectionObserver(
        (entries) => {
          const visible = entries.filter((e) => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
          if (visible[0]) this.activeId.set(visible[0].target.id);
        },
        { rootMargin: '-80px 0px -65% 0px' },
      );
      items.forEach((t) => {
        const el = document.getElementById(t.id);
        if (el) this.observer!.observe(el);
      });
      this.activeId.set(items[0].id);
    });
  }

  protected jump(ev: Event, id: string) {
    ev.preventDefault();
    document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    history.replaceState(null, '', location.pathname + '#' + id);
    this.activeId.set(id);
  }
}
