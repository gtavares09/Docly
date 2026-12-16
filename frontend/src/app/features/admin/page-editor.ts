import { ChangeDetectionStrategy, Component, DestroyRef, computed, effect, inject, input, signal, untracked } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { ApiService, errorMessage } from '../../core/api.service';
import { ApiCodeSample, ApiParam, ApiRequestBody, ApiResponse, HttpMethod, Page, Revision } from '../../core/models';
import { ToastService } from '../../core/ui.service';
import { categoryTree } from '../../shared/category-tree';
import { Icon } from '../../shared/icon';
import { TimeAgoPipe } from '../../shared/pipes';
import { MarkdownView } from '../../shared/markdown-view';
import { SNIPPET_LANGS } from '../../shared/snippets';
import { AdminStore } from './admin-store';
import { BodyEditor, ParamsEditor, ResponsesEditor } from './endpoint-editors';
import { MdEditor } from './md-editor';

type Tab = 'description' | 'params' | 'body' | 'responses' | 'samples';

@Component({
  selector: 'app-page-editor',
  imports: [FormsModule, Icon, MdEditor, ParamsEditor, BodyEditor, ResponsesEditor, TimeAgoPipe, MarkdownView],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './page-editor.html',
  host: {
    '(document:keydown)': 'onKey($event)',
    '(window:beforeunload)': 'onBeforeUnload($event)',
  },
})
export class PageEditor {
  private api = inject(ApiService);
  private toast = inject(ToastService);
  private router = inject(Router);
  protected store = inject(AdminStore);

  readonly pageId = input.required<string>();

  protected readonly methods: HttpMethod[] = ['get', 'post', 'put', 'patch', 'delete', 'head', 'options'];
  protected readonly page = signal<Page | null>(null);
  protected readonly loading = signal(true);
  private requestId = 0;
  protected readonly saving = signal(false);
  protected readonly error = signal('');
  protected readonly tab = signal<Tab>('description');
  protected readonly moreMenu = signal(false);

  // rascunho
  protected readonly title = signal('');
  protected readonly slug = signal('');
  protected readonly excerpt = signal('');
  protected readonly content = signal('');
  protected readonly hidden = signal(false);
  protected readonly method = signal<HttpMethod>('get');
  protected readonly path = signal('');
  protected readonly categoryId = signal(0);
  protected readonly parentId = signal<number | null>(null);
  protected readonly params = signal<ApiParam[]>([]);
  protected readonly body = signal<ApiRequestBody | null>(null);
  protected readonly responses = signal<ApiResponse[]>([]);
  protected readonly deprecated = signal(false);
  protected readonly codeSamples = signal<ApiCodeSample[]>([]);
  private readonly saved = signal('');

  // histórico
  protected readonly historyOpen = signal(false);
  protected readonly revisions = signal<Revision[]>([]);
  protected readonly selectedRevision = signal<Revision | null>(null);
  protected readonly langs = SNIPPET_LANGS;

  protected readonly isEndpoint = computed(() => this.page()?.kind === 'endpoint');
  protected readonly snapshot = computed(() =>
    JSON.stringify({
      t: this.title(), s: this.slug(), e: this.excerpt(), c: this.content(), h: this.hidden(), m: this.method(), p: this.path(),
      cat: this.categoryId(), par: this.parentId(), prm: this.params(), b: this.body(), r: this.responses(), d: this.deprecated(), cs: this.codeSamples(),
    }),
  );
  protected readonly dirty = computed(() => !!this.page() && this.snapshot() !== this.saved());

  protected readonly sectionCategories = computed(() => {
    const p = this.page();
    return p ? this.store.tree()[p.section] : [];
  });
  protected readonly parentOptions = computed(() => {
    const cat = this.sectionCategories().find((c) => c.id === this.categoryId());
    const id = this.page()?.id;
    return (cat?.pages ?? []).filter((p) => p.id !== id && !p.parent_id);
  });
  protected readonly hasChildren = computed(() => {
    const id = this.page()?.id;
    return !!id && !!this.store.findPage(id)?.page.children.length;
  });
  /** Pasta oculta que esconde esta página (a dela ou uma acima); null quando a pasta está publicada. */
  protected readonly hiddenFolder = computed(() => {
    const cats = this.sectionCategories();
    const cat = cats.find((c) => c.id === this.categoryId());
    return cat ? categoryTree(cats).hiddenBy(cat) : null;
  });
  /** Caminho da categoria, com as pastas acima dela ("01 · Conta / Usuários"). */
  protected readonly categoryName = computed(() => {
    const cats = this.sectionCategories();
    const cat = cats.find((c) => c.id === this.categoryId());
    return cat ? categoryTree(cats).path(cat) : '';
  });
  /** Recuo das subcategorias na lista de categorias (o <select> não aceita estilo por opção). */
  protected indent(depth: number): string {
    return '\u00a0\u00a0\u00a0'.repeat(depth);
  }

  protected readonly missingPathParams = computed(() => {
    const names = [...this.path().matchAll(/\{([^}]+)\}/g)].map((m) => m[1]);
    const existing = new Set(this.params().filter((p) => p.in === 'path').map((p) => p.name));
    return names.filter((n) => !existing.has(n));
  });

  constructor() {
    effect(() => {
      const id = Number(this.pageId());
      untracked(() => this.load(id));
    });
    inject(DestroyRef).onDestroy(() => this.store.loadingPageId.set(null));
  }

  private async load(id: number) {
    if (this.dirty() && !confirm('Há alterações não salvas nesta página. Descartar?')) return;
    // Se outra página for aberta antes da resposta chegar, a resposta antiga é ignorada.
    const request = ++this.requestId;
    this.loading.set(true);
    this.error.set('');
    this.store.activePageId.set(id);
    this.store.loadingPageId.set(id);
    try {
      const page = await this.api.page(id);
      if (request !== this.requestId) return;
      this.fill(page);
      this.tab.set('description');
    } catch (e) {
      if (request !== this.requestId) return;
      this.page.set(null);
      this.error.set(errorMessage(e, 'Página não encontrada.'));
    } finally {
      if (request === this.requestId) {
        this.loading.set(false);
        this.store.loadingPageId.set(null);
      }
    }
  }

  private fill(page: Page) {
    this.page.set(page);
    this.store.section.set(page.section);
    this.title.set(page.title);
    this.slug.set(page.slug);
    this.excerpt.set(page.excerpt);
    this.content.set(page.content);
    this.hidden.set(page.hidden);
    this.method.set(page.method);
    this.path.set(page.path);
    this.categoryId.set(page.category_id);
    this.parentId.set(page.parent_id);
    this.params.set(page.api?.parameters ?? []);
    this.body.set(page.api?.requestBody ?? null);
    this.responses.set(page.api?.responses ?? []);
    this.deprecated.set(!!page.api?.deprecated);
    this.codeSamples.set(page.api?.codeSamples ?? []);
    this.saved.set(this.snapshot());
  }

  protected addMissingPathParams() {
    const add = this.missingPathParams().map<ApiParam>((name) => ({ name, in: 'path', required: true, description: '', schema: { type: 'string' } }));
    this.params.update((list) => [...add, ...list]);
  }

  protected async save() {
    const page = this.page();
    if (!page || this.loading() || this.saving() || !this.store.canEdit()) return;
    if (!this.title().trim()) {
      this.toast.error('O título não pode ficar vazio.');
      return;
    }
    this.saving.set(true);
    try {
      const payload: Partial<Page> & { clear_parent?: boolean } = {
        title: this.title(),
        slug: this.slug(),
        excerpt: this.excerpt(),
        content: this.content(),
        hidden: this.hidden(),
      };
      if (this.categoryId() !== page.category_id) payload.category_id = this.categoryId();
      if (this.parentId()) payload.parent_id = this.parentId();
      else if (page.parent_id) payload.clear_parent = true;
      if (page.kind === 'endpoint') {
        payload.method = this.method();
        payload.path = this.path();
        payload.api = {
          parameters: this.params().filter((p) => p.name.trim()),
          requestBody: this.body(),
          responses: this.responses().filter((r) => r.status.trim()),
          codeSamples: this.codeSamples().filter((c) => c.code.trim()),
          deprecated: this.deprecated(),
        };
      }
      const updated = await this.api.updatePage(page.id, payload);
      this.fill(updated);
      await this.store.reloadTree();
      this.toast.show('Página salva');
    } catch (e) {
      this.toast.error(errorMessage(e, 'Não foi possível salvar.'));
    } finally {
      this.saving.set(false);
    }
  }

  protected addSample() {
    const used = new Set(this.codeSamples().map((c) => c.lang));
    const lang = this.langs.find((l) => !used.has(l.id))?.id ?? 'shell';
    this.codeSamples.update((list) => [...list, { lang, label: '', code: '' }]);
  }

  protected patchSample(i: number, change: Partial<ApiCodeSample>) {
    this.codeSamples.update((list) => list.map((c, idx) => (idx === i ? { ...c, ...change } : c)));
  }

  protected removeSample(i: number) {
    this.codeSamples.update((list) => list.filter((_, idx) => idx !== i));
  }

  protected async openHistory() {
    this.moreMenu.set(false);
    const page = this.page();
    if (!page) return;
    this.historyOpen.set(true);
    this.selectedRevision.set(null);
    try {
      const list = await this.api.revisions(page.id);
      this.revisions.set(list);
      this.selectedRevision.set(list[0] ?? null);
    } catch (e) {
      this.toast.error(errorMessage(e));
    }
  }

  protected async restore(rev: Revision) {
    const page = this.page();
    if (!page) return;
    if (this.dirty() && !confirm('Há alterações não salvas que serão perdidas. Restaurar mesmo assim?')) return;
    try {
      const updated = await this.api.restoreRevision(page.id, rev.id);
      this.fill(updated);
      await this.store.reloadTree();
      this.historyOpen.set(false);
      this.toast.show('Versão anterior restaurada');
    } catch (e) {
      this.toast.error(errorMessage(e));
    }
  }

  protected async toggleHidden() {
    this.hidden.set(!this.hidden());
  }

  protected async duplicate() {
    this.moreMenu.set(false);
    const page = this.page();
    if (!page) return;
    try {
      const copy = await this.api.duplicatePage(page.id);
      await this.store.reloadTree();
      this.router.navigate(['/dashboard', this.store.project()!.id, 'pages', copy.id]);
      this.toast.show('Cópia criada como oculta');
    } catch (e) {
      this.toast.error(errorMessage(e));
    }
  }

  protected async remove() {
    this.moreMenu.set(false);
    const page = this.page();
    if (!page || !confirm(`Excluir a página "${page.title}"? Esta ação não pode ser desfeita.`)) return;
    try {
      await this.api.deletePage(page.id);
      this.saved.set(this.snapshot());
      this.page.set(null);
      await this.store.reloadTree();
      this.router.navigate(['/dashboard', this.store.project()!.id]);
      this.toast.show('Página excluída');
    } catch (e) {
      this.toast.error(errorMessage(e));
    }
  }

  protected viewUrl(): string {
    const p = this.page();
    return p ? this.store.docsUrl(p.section, this.saved() ? p.slug : p.slug) : '#';
  }

  protected onKey(ev: KeyboardEvent) {
    if ((ev.metaKey || ev.ctrlKey) && ev.key.toLowerCase() === 's') {
      ev.preventDefault();
      this.save();
    }
  }

  protected onBeforeUnload(ev: BeforeUnloadEvent) {
    if (this.dirty()) {
      ev.preventDefault();
      ev.returnValue = '';
    }
  }
}
