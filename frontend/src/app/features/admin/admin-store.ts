import { Injectable, computed, inject, signal } from '@angular/core';
import { ApiService } from '../../core/api.service';
import { Project, ProjectTree, Role, Section, TreeCategory, TreePage, Version, canRole } from '../../core/models';
import { persist, store } from '../../core/ui.service';

/** Estado do painel de um projeto (projeto, versões e árvore de páginas da versão aberta). */
@Injectable()
export class AdminStore {
  private api = inject(ApiService);

  readonly project = signal<Project | null>(null);
  readonly versions = signal<Version[]>([]);
  readonly versionId = signal<number | null>(null);
  readonly tree = signal<ProjectTree>({ version_id: 0, guides: [], reference: [] });
  readonly section = signal<Section>('guides');
  readonly loading = signal(true);
  readonly error = signal('');
  /** Página aberta no editor, para destacar na árvore. */
  readonly activePageId = signal<number | null>(null);
  /** Página que o editor está carregando: a árvore mostra o indicador no item. */
  readonly loadingPageId = signal<number | null>(null);

  readonly role = computed<Role>(() => this.project()?.role ?? 'viewer');
  readonly canEdit = computed(() => canRole(this.role(), 'editor'));
  readonly canAdmin = computed(() => canRole(this.role(), 'admin'));
  readonly version = computed(() => this.versions().find((v) => v.id === this.versionId()) ?? null);
  readonly categories = computed(() => this.tree()[this.section()]);
  readonly allCategories = computed(() => [...this.tree().guides, ...this.tree().reference]);

  async load(id: number) {
    this.loading.set(true);
    this.error.set('');
    try {
      const [project, versions] = await Promise.all([this.api.project(id), this.api.versions(id)]);
      this.project.set(project);
      this.versions.set(versions);
      const saved = store<number | null>(`docly:admin-version:${id}`, null);
      const initial = versions.find((v) => v.id === saved) ?? versions.find((v) => v.is_default) ?? versions[0];
      this.versionId.set(initial?.id ?? null);
      this.tree.set(await this.api.tree(id, initial?.id));
    } catch {
      this.error.set('Projeto não encontrado ou sem permissão de acesso.');
    } finally {
      this.loading.set(false);
    }
  }

  async selectVersion(id: number) {
    const p = this.project();
    if (!p) return;
    this.versionId.set(id);
    persist(`docly:admin-version:${p.id}`, id);
    this.tree.set(await this.api.tree(p.id, id));
  }

  async reloadTree() {
    const p = this.project();
    if (p) this.tree.set(await this.api.tree(p.id, this.versionId()));
  }

  async reloadProject() {
    const p = this.project();
    if (p) this.project.set(await this.api.project(p.id));
  }

  async reloadVersions() {
    const p = this.project();
    if (!p) return;
    const versions = await this.api.versions(p.id);
    this.versions.set(versions);
    if (!versions.some((v) => v.id === this.versionId())) {
      await this.selectVersion((versions.find((v) => v.is_default) ?? versions[0]).id);
    }
  }

  findPage(id: number): { page: TreePage; category: TreeCategory } | null {
    for (const category of this.allCategories()) {
      const walk = (pages: TreePage[]): TreePage | null => {
        for (const p of pages) {
          if (p.id === id) return p;
          const c = walk(p.children);
          if (c) return c;
        }
        return null;
      };
      const page = walk(category.pages);
      if (page) return { page, category };
    }
    return null;
  }

  /** Link para o portal público (com a versão aberta no painel e pré-visualização de páginas ocultas). */
  docsUrl(section?: Section, slug?: string): string {
    const p = this.project();
    if (!p) return '#';
    const v = this.version();
    const base = v && !v.is_default ? `/docs/${p.slug}/v/${v.slug}` : `/docs/${p.slug}`;
    return section && slug ? `${base}/${section}/${slug}?preview=1` : `${base}?preview=1`;
  }
}
