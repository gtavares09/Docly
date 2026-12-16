import { CdkDrag, CdkDragDrop, CdkDragHandle, CdkDropList, CdkDropListGroup, moveItemInArray, transferArrayItem } from '@angular/cdk/drag-drop';
import { NgTemplateOutlet } from '@angular/common';
import { ChangeDetectionStrategy, Component, DestroyRef, Injector, afterNextRender, computed, effect, inject, signal, untracked } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { ApiService, errorMessage } from '../../core/api.service';
import { AuthService } from '../../core/auth.service';
import { HttpMethod, ROLE_LABELS, Section, TreeCategory, TreePage, Version } from '../../core/models';
import { ThemeService, ToastService, persist, store as readStore } from '../../core/ui.service';
import { Brand } from '../../shared/brand';
import { categoryTree } from '../../shared/category-tree';
import { Icon } from '../../shared/icon';
import { ModalOverlay } from '../../shared/modal-overlay';
import { SideResizer } from '../../shared/side-resizer';
import { METHOD_SHORT } from '../docs/docs-store';
import { AdminStore } from './admin-store';

type Dialog =
  | { kind: 'page'; category: TreeCategory }
  | { kind: 'category'; parent?: TreeCategory }
  | { kind: 'rename'; category: TreeCategory };

/** Posição do menu "⋮" da pasta, presa à janela (px a partir de cada borda; null = não usa). */
interface MenuPos {
  top: number | null;
  bottom: number | null;
  left: number | null;
  right: number | null;
}

/** Tamanho aproximado do menu da pasta, para decidir se abre para baixo/cima e para a esquerda/direita. */
const MENU_W = 230;
const MENU_H = 360;
/** Distância mínima entre o menu e a borda da janela. */
const MENU_GAP = 8;

@Component({
  selector: 'app-admin-shell',
  imports: [RouterOutlet, RouterLink, RouterLinkActive, NgTemplateOutlet, FormsModule, CdkDropListGroup, CdkDropList, CdkDrag, CdkDragHandle, Brand, Icon, ModalOverlay, SideResizer],
  providers: [AdminStore],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './admin-shell.html',
  host: { class: 'admin' },
})
export class AdminShell {
  protected store = inject(AdminStore);
  protected theme = inject(ThemeService);
  protected auth = inject(AuthService);
  private api = inject(ApiService);
  private toast = inject(ToastService);
  private route = inject(ActivatedRoute);
  private router = inject(Router);
  private injector = inject(Injector);

  protected readonly short = METHOD_SHORT;
  protected readonly methods: HttpMethod[] = ['get', 'post', 'put', 'patch', 'delete'];
  protected readonly dialog = signal<Dialog | null>(null);
  protected readonly busy = signal(false);
  protected readonly menuFor = signal<number | null>(null);
  protected readonly menuPos = signal<MenuPos>({ top: null, bottom: null, left: null, right: null });
  /** Remove os ouvintes que fecham o menu ao rolar ou redimensionar a janela. */
  private menuCleanup: (() => void) | null = null;
  protected readonly sideOpen = signal(false);
  protected readonly versionsOpen = signal(false);
  /** Grupos recolhidos na árvore (por id da categoria, salvo por projeto). */
  private readonly collapsedCats = signal<Record<number, boolean>>({});
  /** Pastas e subpastas da seção aberta. */
  protected readonly tree = computed(() => categoryTree(this.store.categories()));
  protected readonly allCollapsed = computed(() => {
    const active = this.store.activePageId();
    const cats = this.store.categories().filter((c) => !this.holdsPage(c, active));
    return cats.length > 0 && cats.every((c) => this.isCatCollapsed(c.id));
  });
  protected readonly roleLabels = ROLE_LABELS;
  protected newVersionName = '';
  protected newVersionBeta = false;
  protected forkFrom: number | null = null;

  // formulário dos diálogos
  protected newTitle = '';
  protected newKind: 'doc' | 'endpoint' = 'doc';
  protected newMethod: HttpMethod = 'get';
  protected newPath = '/';

  constructor() {
    inject(DestroyRef).onDestroy(() => this.closeMenus());
    this.route.paramMap.subscribe((p) => {
      const id = Number(p.get('projectId'));
      if (id && id !== this.store.project()?.id) {
        this.collapsedCats.set(readStore(`docly:admin-collapsed:${id}`, {}));
        this.store.load(id);
      }
    });
    // Ao abrir uma página de um grupo recolhido, o grupo e as pastas acima dele se abrem.
    effect(() => {
      const active = this.store.activePageId();
      const found = active ? this.store.findPage(active) : null;
      if (!found) return;
      const ancestors = categoryTree(this.store.allCategories()).ancestors(found.category);
      untracked(() => {
        for (const c of [found.category, ...ancestors]) if (this.isCatCollapsed(c.id)) this.setCat(c.id, false);
      });
    });
  }

  protected setSection(s: Section) {
    this.store.section.set(s);
  }

  protected openPageDialog(category: TreeCategory) {
    this.closeMenus();
    this.newTitle = '';
    this.newKind = category.section === 'reference' ? 'endpoint' : 'doc';
    this.newMethod = 'get';
    this.newPath = '/';
    this.dialog.set({ kind: 'page', category });
  }

  /** Nova categoria na raiz ou, com `parent`, dentro de outra (subcategoria). */
  protected openCategoryDialog(parent?: TreeCategory) {
    this.closeMenus();
    this.newTitle = '';
    this.dialog.set({ kind: 'category', parent });
  }

  protected dialogTitle(d: Dialog): string {
    if (d.kind === 'page') return `Nova página em ${d.category.title}`;
    if (d.kind === 'rename') return 'Renomear categoria';
    return d.parent ? `Nova subcategoria em ${d.parent.title}` : 'Nova categoria';
  }

  protected openRename(category: TreeCategory) {
    this.closeMenus();
    this.newTitle = category.title;
    this.dialog.set({ kind: 'rename', category });
  }

  protected async submitDialog() {
    const d = this.dialog();
    const project = this.store.project();
    if (!d || !project || !this.newTitle.trim()) return;
    this.busy.set(true);
    try {
      if (d.kind === 'page') {
        const page = await this.api.createPage(project.id, {
          category_id: d.category.id,
          title: this.newTitle.trim(),
          kind: this.newKind,
          method: this.newMethod,
          path: this.newKind === 'endpoint' ? this.newPath.trim() || '/' : '',
        });
        await this.store.reloadTree();
        this.router.navigate(['/dashboard', project.id, 'pages', page.id]);
        this.toast.show('Página criada');
      } else if (d.kind === 'category') {
        await this.api.createCategory(project.id, this.newTitle.trim(), this.store.section(), this.store.versionId(), d.parent?.id);
        if (d.parent) this.setCat(d.parent.id, false);
        await this.store.reloadTree();
        this.toast.show(d.parent ? 'Subcategoria criada' : 'Categoria criada');
      } else {
        await this.api.updateCategory(d.category.id, { title: this.newTitle.trim() });
        await this.store.reloadTree();
        this.toast.show('Categoria renomeada');
      }
      this.dialog.set(null);
    } catch (e) {
      this.toast.error(errorMessage(e));
    } finally {
      this.busy.set(false);
    }
  }

  protected async deleteCategory(category: TreeCategory) {
    this.closeMenus();
    const count = this.tree().pages(category).length;
    const subs = this.countSubcategories(category);
    const inside = [subs ? `${subs} subcategoria(s)` : '', count ? `${count} página(s)` : ''].filter(Boolean).join(' e ');
    const msg = inside
      ? `Excluir a categoria "${category.title}" com ${inside} dentro dela? Esta ação não pode ser desfeita.`
      : `Excluir a categoria "${category.title}"?`;
    if (!confirm(msg)) return;
    try {
      await this.api.deleteCategory(category.id);
      await this.store.reloadTree();
      const active = this.store.activePageId();
      if (active && !this.store.findPage(active)) this.router.navigate(['/dashboard', this.store.project()!.id]);
      this.toast.show('Categoria excluída');
    } catch (e) {
      this.toast.error(errorMessage(e));
    }
  }

  private countSubcategories(category: TreeCategory): number {
    return this.tree()
      .children(category)
      .reduce((n, c) => n + 1 + this.countSubcategories(c), 0);
  }

  /**
   * Oculta ou publica a pasta inteira (subpastas e páginas, inclusive as criadas depois).
   * O "oculta" de cada página não muda: ao publicar, quem estava oculta uma a uma continua oculta.
   */
  protected async toggleCategoryHidden(category: TreeCategory) {
    this.closeMenus();
    const hidden = !category.hidden;
    const count = this.tree().pages(category).length;
    try {
      await this.api.updateCategory(category.id, { hidden });
      await this.store.reloadTree();
      const fresh = this.store.categories().find((c) => c.id === category.id);
      const still = fresh ? this.tree().hiddenBy(fresh) : null;
      if (hidden) {
        this.toast.show(`Pasta oculta: ${count} página(s) agora só aparecem para quem está logado.`);
      } else if (still) {
        this.toast.show(`Pasta publicada, mas continua oculta porque a pasta "${still.title}" (acima dela) está oculta.`, 'info', 6000);
      } else {
        this.toast.show('Pasta publicada. Páginas ocultas uma a uma continuam ocultas.');
      }
    } catch (e) {
      this.toast.error(errorMessage(e));
    }
  }

  /** Muda a posição entre as categorias do mesmo nível (as da raiz ou as de dentro da mesma pasta). */
  protected async moveCategory(category: TreeCategory, delta: number) {
    this.closeMenus();
    const tree = this.tree();
    const parent = this.store.categories().find((c) => c.id === category.parent_id);
    const list = [...(parent ? tree.children(parent) : tree.roots)];
    const i = list.findIndex((c) => c.id === category.id);
    const j = i + delta;
    if (i < 0 || j < 0 || j >= list.length) return;
    moveItemInArray(list, i, j);
    try {
      await this.api.reorder(this.store.project()!.id, list.map((c, order) => ({ id: c.id, type: 'category' as const, order })));
      await this.store.reloadTree();
    } catch (e) {
      this.toast.error(errorMessage(e));
    }
  }

  protected async dropPage(ev: CdkDragDrop<TreePage[], TreePage[], TreePage>, target: TreeCategory) {
    const source = this.store.categories().find((c) => c.pages === ev.previousContainer.data);
    if (ev.previousContainer === ev.container) {
      if (ev.previousIndex === ev.currentIndex) return;
      moveItemInArray(ev.container.data, ev.previousIndex, ev.currentIndex);
    } else {
      transferArrayItem(ev.previousContainer.data, ev.container.data, ev.previousIndex, ev.currentIndex);
    }
    const items = target.pages.map((p, order) => ({ id: p.id, type: 'page' as const, order, category_id: target.id }));
    if (source && source !== target) items.push(...source.pages.map((p, order) => ({ id: p.id, type: 'page' as const, order, category_id: source.id })));
    this.store.tree.update((t) => ({ ...t }));
    try {
      await this.api.reorder(this.store.project()!.id, items);
      await this.store.reloadTree();
    } catch (e) {
      this.toast.error(errorMessage(e));
      await this.store.reloadTree();
    }
  }

  /** A página está nesta pasta ou numa subpasta dela. */
  private holdsPage(cat: TreeCategory, pageId: number | null): boolean {
    return pageId != null && this.tree().pages(cat).some((p) => p.id === pageId);
  }

  protected isCatCollapsed(id: number): boolean {
    return !!this.collapsedCats()[id];
  }

  protected toggleCat(id: number) {
    this.setCat(id, !this.isCatCollapsed(id));
  }

  private setCat(id: number, collapsed: boolean) {
    this.collapsedCats.update((m) => ({ ...m, [id]: collapsed }));
    this.saveCollapsed();
  }

  protected setAllCats(collapsed: boolean) {
    const next = { ...this.collapsedCats() };
    const active = this.store.activePageId();
    for (const c of this.store.categories()) next[c.id] = collapsed && !this.holdsPage(c, active);
    this.collapsedCats.set(next);
    this.saveCollapsed();
  }

  private saveCollapsed() {
    const id = this.store.project()?.id;
    if (id) persist(`docly:admin-collapsed:${id}`, this.collapsedCats());
  }

  protected openVersions() {
    this.newVersionName = '';
    this.newVersionBeta = false;
    this.forkFrom = this.store.versionId();
    this.versionsOpen.set(true);
  }

  protected async createVersion() {
    const p = this.store.project();
    if (!p || !this.newVersionName.trim()) return;
    this.busy.set(true);
    try {
      const v = await this.api.createVersion(p.id, { name: this.newVersionName.trim(), fork_from_id: this.forkFrom, is_beta: this.newVersionBeta });
      await this.store.reloadVersions();
      await this.store.selectVersion(v.id);
      this.newVersionName = '';
      this.toast.show(`Versão ${v.name} criada`);
    } catch (e) {
      this.toast.error(errorMessage(e));
    } finally {
      this.busy.set(false);
    }
  }

  protected async updateVersion(v: Version, change: Partial<Version>) {
    try {
      await this.api.updateVersion(this.store.project()!.id, v.id, change);
      await this.store.reloadVersions();
    } catch (e) {
      this.toast.error(errorMessage(e));
    }
  }

  protected async deleteVersion(v: Version) {
    if (!confirm(`Excluir a versão ${v.name} com todas as páginas dela? Esta ação não pode ser desfeita.`)) return;
    try {
      await this.api.deleteVersion(this.store.project()!.id, v.id);
      await this.store.reloadVersions();
      this.toast.show('Versão excluída');
    } catch (e) {
      this.toast.error(errorMessage(e));
    }
  }

  /**
   * Abre o menu abaixo do botão, preso à janela: a barra lateral rola e cortaria um menu posicionado
   * dentro dela. Sem espaço embaixo, abre para cima; sem espaço à esquerda, cresce para a direita.
   */
  protected toggleMenu(ev: Event, id: number) {
    ev.stopPropagation();
    if (this.menuFor() === id) {
      this.closeMenus();
      return;
    }
    const r = (ev.currentTarget as HTMLElement).getBoundingClientRect();
    const down = window.innerHeight - r.bottom >= MENU_H || r.top < MENU_H;
    const leftward = r.right >= MENU_W + 8;
    this.menuPos.set({
      top: down ? r.bottom + 6 : null,
      bottom: down ? null : window.innerHeight - r.top + 6,
      left: leftward ? null : Math.max(8, r.left),
      right: leftward ? window.innerWidth - r.right : null,
    });
    this.menuFor.set(id);
    afterNextRender(() => this.fitMenu(), { injector: this.injector });
    // Preso à janela, o menu ficaria para trás se a barra rolasse: rolar ou redimensionar fecha.
    this.menuCleanup?.();
    const close = () => this.closeMenus();
    window.addEventListener('scroll', close, true);
    window.addEventListener('resize', close);
    this.menuCleanup = () => {
      window.removeEventListener('scroll', close, true);
      window.removeEventListener('resize', close);
    };
  }

  /** Depois de desenhado, o menu cabe inteiro na janela (a altura muda com o nome da pasta e as opções). */
  private fitMenu() {
    const el = document.querySelector<HTMLElement>('.menu.menu-fixed');
    if (!el) return;
    // offsetHeight: a altura de verdade (o getBoundingClientRect pega o menu ainda encolhido pela animação)
    const height = el.offsetHeight;
    const room = window.innerHeight - MENU_GAP;
    const clamp = (v: number) => Math.min(Math.max(MENU_GAP, v), Math.max(MENU_GAP, room - height));
    this.menuPos.update((p) => (p.top !== null ? { ...p, top: clamp(p.top) } : p.bottom !== null ? { ...p, bottom: clamp(p.bottom) } : p));
  }

  protected closeMenus() {
    this.menuFor.set(null);
    this.menuCleanup?.();
    this.menuCleanup = null;
  }
}
