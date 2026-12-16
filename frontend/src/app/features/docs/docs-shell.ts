import { NgTemplateOutlet } from '@angular/common';
import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  ElementRef,
  Injector,
  afterNextRender,
  computed,
  effect,
  inject,
  signal,
  untracked,
  viewChild,
} from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { ActivatedRoute, NavigationEnd, Router, RouterLink, RouterOutlet } from '@angular/router';
import { combineLatest, filter, map } from 'rxjs';
import { AuthService } from '../../core/auth.service';
import { HttpMethod, Section, TreeCategory, TreePage } from '../../core/models';
import { ThemeService, ToastService, copyText, persist, store } from '../../core/ui.service';
import { Brand } from '../../shared/brand';
import { categoryTree } from '../../shared/category-tree';
import { Icon } from '../../shared/icon';
import { postmanEnvironment } from '../../shared/request-tools';
import { SideResizer } from '../../shared/side-resizer';
import { centerScrollTop } from '../../shared/sidebar-scroll';
import { AskPanel } from './ask-panel';
import { ConsoleStore } from './console-store';
import { DocsStore, METHOD_SHORT } from './docs-store';
import { RequestsPanel } from './requests-panel';
import { SearchDialog } from './search-dialog';

/** Duração da animação que abre um grupo da barra lateral (.nav-cat-body em styles/_docs.scss). */
const NAV_EXPAND_MS = 220;

@Component({
  selector: 'app-docs-shell',
  imports: [RouterOutlet, RouterLink, NgTemplateOutlet, Brand, Icon, SearchDialog, AskPanel, RequestsPanel, SideResizer],
  providers: [DocsStore, ConsoleStore],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './docs-shell.html',
  host: {
    class: 'docs',
    '[style.--accent]': 'accent()',
    '[style.--brand-color]': 'accent()',
    '(document:keydown)': 'onKey($event)',
  },
})
export class DocsShell {
  protected store = inject(DocsStore);
  protected theme = inject(ThemeService);
  protected cs = inject(ConsoleStore);
  private toast = inject(ToastService);
  private route = inject(ActivatedRoute);
  protected router = inject(Router);
  protected auth = inject(AuthService);

  protected readonly short = METHOD_SHORT;
  protected readonly isMac = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent);
  protected readonly menuOpen = signal(false);
  private readonly manual = signal<Record<number, boolean>>({});
  private readonly dismissed = signal<string>(store('docly:banner-dismissed', ''));
  /** Grupos recolhidos na barra lateral, por seção e slug da categoria (salvo por projeto). */
  private readonly collapsedCats = signal<Record<string, boolean>>({});
  private styleEl: HTMLStyleElement | null = null;
  private readonly injector = inject(Injector);
  private readonly sidebarEl = viewChild<ElementRef<HTMLElement>>('sidebarEl');
  private revealTimer: ReturnType<typeof setTimeout> | undefined;
  /** A primeira rolagem (ao carregar a página) é instantânea; as seguintes, suaves. */
  private sidebarPlaced = false;

  private readonly url = toSignal(
    this.router.events.pipe(
      filter((e) => e instanceof NavigationEnd),
      map(() => this.router.url),
    ),
    { initialValue: this.router.url },
  );

  private readonly parts = computed(() => {
    const segs = this.url().split(/[?#]/)[0].split('/').filter(Boolean); // docs, slug, [v, versão], seção, página
    const offset = segs[2] === 'v' ? 4 : 2;
    return { section: segs[offset] ?? '', page: decodeURIComponent(segs[offset + 1] ?? '') };
  });
  protected readonly section = computed(() => this.parts().section);
  protected readonly pageSlug = computed(() => this.parts().page);
  protected readonly project = this.store.project;
  protected readonly accent = computed(() => this.project()?.primary_color || '#2f5bea');
  protected readonly showSidebar = computed(() => this.section() === 'guides' || this.section() === 'reference');

  protected readonly sidebar = computed(() => {
    const nav = this.store.nav();
    if (!nav) return [];
    return this.section() === 'reference' ? nav.reference : nav.guides;
  });

  /** Pastas e subpastas da seção aberta. */
  protected readonly tree = computed(() => categoryTree(this.sidebar()));

  /** Todos os grupos recolhidos (os que levam à página aberta não contam, eles ficam sempre à mão). */
  protected readonly allCollapsed = computed(() => {
    const page = this.pageSlug();
    const cats = this.sidebar().filter((c) => !this.holdsPage(c, page));
    return cats.length > 0 && cats.every((c) => this.isCatCollapsed(c));
  });

  protected readonly banner = computed(() => {
    const p = this.project();
    if (!p?.announcement) return null;
    return this.dismissed() === p.announcement ? null : p.announcement;
  });

  protected readonly bannerLink = computed(() => {
    const link = this.project()?.announcement_link || '';
    if (!link) return null;
    const internal = link.startsWith('/') && !link.startsWith('//');
    return { href: internal ? this.store.linkBase() + link : link, internal };
  });

  constructor() {
    combineLatest([this.route.paramMap, this.route.queryParamMap]).subscribe(([params, query]) => {
      const slug = params.get('slug') ?? '';
      const version = params.get('version');
      const preview = query.get('preview') === '1';
      if (slug !== this.store.slug() || version !== this.store.requestedVersion()) this.store.load(slug, version, preview);
    });
    effect(() => {
      const name = this.project()?.name;
      if (name) document.title = `${name} · Documentação`;
    });
    // CSS personalizado do projeto (apenas estilos, aplicados só enquanto o portal está aberto)
    effect(() => {
      const css = this.project()?.custom_css ?? '';
      if (!this.styleEl) {
        this.styleEl = document.createElement('style');
        this.styleEl.setAttribute('data-docly-custom', '');
        document.head.appendChild(this.styleEl);
      }
      this.styleEl.textContent = css.replace(/<\/?style[^>]*>/gi, '');
    });
    inject(DestroyRef).onDestroy(() => {
      this.styleEl?.remove();
      clearTimeout(this.revealTimer);
    });

    // Carrega os grupos recolhidos salvos para este projeto.
    effect(() => {
      const slug = this.store.slug();
      if (slug) this.collapsedCats.set(store(`docly:nav-collapsed:${slug}`, {}));
    });
    // Ao abrir uma página (pela busca, por link…), o grupo dela e as pastas acima dele se abrem,
    // e a barra lateral rola até ela para o leitor ver onde está.
    effect(() => {
      const page = this.pageSlug();
      const tree = this.tree();
      if (!page) return;
      untracked(() => {
        const owner = tree.owner(page);
        let opened = false;
        for (const c of owner ? [owner, ...tree.ancestors(owner)] : []) {
          if (this.isCatCollapsed(c)) {
            this.setCat(c, false);
            opened = true;
          }
        }
        this.revealActive(opened);
      });
    });
  }

  /** Leva a barra lateral até a página aberta, depois que ela aparece na tela. */
  private revealActive(waitExpand: boolean) {
    clearTimeout(this.revealTimer);
    afterNextRender(
      () => {
        // Com um grupo abrindo, a posição do item só vale depois da animação.
        if (waitExpand) this.revealTimer = setTimeout(() => this.scrollToActive(), NAV_EXPAND_MS + 30);
        else this.scrollToActive();
      },
      { injector: this.injector },
    );
  }

  private scrollToActive() {
    const aside = this.sidebarEl()?.nativeElement;
    const link = aside?.querySelector<HTMLElement>('.nav-link.active');
    if (!aside || !link) return;
    const box = aside.getBoundingClientRect();
    const top = centerScrollTop({ top: box.top, height: aside.clientHeight, scrollTop: aside.scrollTop }, link.getBoundingClientRect());
    const first = !this.sidebarPlaced;
    this.sidebarPlaced = true;
    if (top === null) return;
    const reduceMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    aside.scrollTo({ top, behavior: first || reduceMotion ? 'auto' : 'smooth' });
  }

  private catKey(cat: TreeCategory): string {
    return `${cat.section}:${cat.slug}`;
  }

  protected isCatCollapsed(cat: TreeCategory): boolean {
    return !!this.collapsedCats()[this.catKey(cat)];
  }

  protected toggleCat(cat: TreeCategory) {
    this.setCat(cat, !this.isCatCollapsed(cat));
  }

  private setCat(cat: TreeCategory, collapsed: boolean) {
    this.collapsedCats.update((m) => ({ ...m, [this.catKey(cat)]: collapsed }));
    persist(`docly:nav-collapsed:${this.store.slug()}`, this.collapsedCats());
  }

  protected setAllCats(collapsed: boolean) {
    const next = { ...this.collapsedCats() };
    // Mantém abertos o grupo da página que está sendo lida e as pastas acima dele.
    for (const c of this.sidebar()) next[this.catKey(c)] = collapsed && !this.holdsPage(c, this.pageSlug());
    this.collapsedCats.set(next);
    persist(`docly:nav-collapsed:${this.store.slug()}`, next);
  }

  /** A página está nesta pasta ou numa subpasta dela. */
  private holdsPage(cat: TreeCategory, slug: string): boolean {
    return !!slug && this.tree().pages(cat).some((p) => p.slug === slug);
  }

  protected catMethods(cat: TreeCategory): HttpMethod[] {
    const order: HttpMethod[] = ['get', 'post', 'put', 'patch', 'delete'];
    const found = new Set(this.tree().pages(cat).filter((p) => p.kind === 'endpoint').map((p) => p.method));
    return order.filter((m) => found.has(m));
  }

  protected sectionLink(section: Section) {
    const first = this.store.firstPage(section);
    return first ? [this.store.linkBase(), section, first.slug] : [this.store.linkBase()];
  }

  protected switchVersion(slug: string) {
    const target = this.store.nav()?.versions.find((v) => v.slug === slug);
    if (!target) return;
    const base = this.store.versionLink(target.slug, target.is_default);
    const section = this.section();
    const page = this.pageSlug();
    // Tenta abrir a mesma página na outra versão; a página de erro oferece a busca se ela não existir lá.
    this.router.navigateByUrl(section && page ? `${base}/${section}/${page}` : base);
  }

  protected dismissBanner() {
    const text = this.project()?.announcement ?? '';
    this.dismissed.set(text);
    persist('docly:banner-dismissed', text);
  }

  protected isOpen(p: TreePage): boolean {
    const m = this.manual()[p.id];
    if (m !== undefined) return m;
    const active = this.pageSlug();
    return p.slug === active || p.children.some((c) => c.slug === active);
  }

  protected toggle(ev: Event, p: TreePage) {
    ev.preventDefault();
    ev.stopPropagation();
    const current = this.isOpen(p);
    this.manual.update((m) => ({ ...m, [p.id]: !current }));
  }

  protected openAsk(seed = '') {
    this.store.askSeed.set(seed);
    this.store.searchOpen.set(false);
    this.store.askOpen.set(true);
  }

  /** Endereço público da coleção: no Postman, Import > Link, e dá para reimportar quando a API mudar. */
  protected postmanUrl(): string {
    const v = this.store.versionParam();
    return `${location.origin}/api/public/projects/${this.store.slug()}/postman.json${v ? `?version=${v}` : ''}`;
  }

  protected async copyPostmanLink() {
    if (await copyText(this.postmanUrl())) this.toast.show('Link copiado. No Postman: Import > Link, cole e confirme.', 'info', 5000);
  }

  protected downloadPostmanEnv() {
    const env = this.cs.env();
    const p = this.project();
    if (!env || !p) return;
    const text = postmanEnvironment({ name: `${p.name} · ${env.name}`, baseUrl: env.url, auth: this.cs.auth() });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([text], { type: 'application/json' }));
    a.download = `${this.store.slug()}-${env.name.toLowerCase().replace(/[^a-z0-9]+/g, '-')}.postman_environment.json`;
    a.click();
    URL.revokeObjectURL(a.href);
    this.toast.show('Ambiente baixado. No Postman: Import > arraste o arquivo e preencha a chave.');
  }

  protected externalLink(url: string): boolean {
    return /^https?:\/\//.test(url) || url.startsWith('mailto:');
  }

  protected onKey(ev: KeyboardEvent) {
    const target = ev.target as HTMLElement;
    const typing = ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName) || target.isContentEditable;
    if ((ev.metaKey || ev.ctrlKey) && ev.key.toLowerCase() === 'k') {
      ev.preventDefault();
      this.store.searchOpen.set(true);
    } else if ((ev.metaKey || ev.ctrlKey) && ev.key.toLowerCase() === 'i' && this.project()?.ai_enabled) {
      ev.preventDefault();
      this.openAsk();
    } else if ((ev.metaKey || ev.ctrlKey) && ev.key.toLowerCase() === 'j') {
      ev.preventDefault();
      this.cs.panelOpen.set(!this.cs.panelOpen());
    } else if (ev.key === '/' && !typing) {
      ev.preventDefault();
      this.store.searchOpen.set(true);
    }
  }
}
