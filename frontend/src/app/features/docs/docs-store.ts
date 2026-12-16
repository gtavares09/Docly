import { Injectable, computed, inject, signal } from '@angular/core';
import { ApiService, errorMessage } from '../../core/api.service';
import { PublicNav, Section, TreePage } from '../../core/models';

/** Estado compartilhado do portal público de uma documentação. */
@Injectable()
export class DocsStore {
  private api = inject(ApiService);

  readonly slug = signal('');
  /** Versão pedida na URL (/docs/:slug/v/:version); null = versão padrão. */
  readonly requestedVersion = signal<string | null>(null);
  readonly nav = signal<PublicNav | null>(null);
  readonly loading = signal(true);
  readonly error = signal('');
  readonly preview = signal(false);
  readonly searchOpen = signal(false);
  readonly askOpen = signal(false);
  /** Pergunta inicial vinda da busca ("Perguntar à IA sobre …"). */
  readonly askSeed = signal('');
  /** Página que está carregando ("reference/listar-usuarios"): a barra lateral mostra o indicador no item. */
  readonly loadingPage = signal<string | null>(null);

  readonly project = computed(() => this.nav()?.project ?? null);
  readonly version = computed(() => this.nav()?.version ?? null);
  /** Slug da versão para chamadas à API (null quando é a padrão). */
  readonly versionParam = computed(() => {
    const v = this.version();
    return v && !v.is_default ? v.slug : null;
  });
  readonly linkBase = computed(() => {
    const v = this.versionParam();
    return v ? `/docs/${this.slug()}/v/${v}` : `/docs/${this.slug()}`;
  });

  async load(slug: string, version: string | null, preview: boolean) {
    this.slug.set(slug);
    this.requestedVersion.set(version);
    this.preview.set(preview);
    this.loading.set(true);
    this.error.set('');
    try {
      this.nav.set(await this.api.publicNav(slug, version, preview));
    } catch (e) {
      this.nav.set(null);
      this.error.set(errorMessage(e, 'Documentação não encontrada.'));
    } finally {
      this.loading.set(false);
    }
  }

  firstPage(section: Section): TreePage | null {
    const cats = this.nav()?.[section] ?? [];
    for (const c of cats) if (c.pages.length) return c.pages[0];
    return null;
  }

  /**
   * A página como está na barra lateral, com a pasta dela. Serve para mostrar título, método e rota
   * na hora do clique, enquanto o resto da página ainda está carregando.
   */
  findPage(section: Section, slug: string): { page: TreePage; category: string } | null {
    const find = (pages: TreePage[]): TreePage | null => {
      for (const p of pages) {
        const found = p.slug === slug ? p : find(p.children);
        if (found) return found;
      }
      return null;
    };
    for (const c of this.nav()?.[section] ?? []) {
      const page = find(c.pages);
      if (page) return { page, category: c.title };
    }
    return null;
  }

  /** Link para a mesma documentação em outra versão. */
  versionLink(slug: string, isDefault: boolean): string {
    return isDefault ? `/docs/${this.slug()}` : `/docs/${this.slug()}/v/${slug}`;
  }
}

export const METHOD_SHORT: Record<string, string> = { get: 'get', post: 'post', put: 'put', patch: 'patch', delete: 'del', head: 'head', options: 'opt' };
