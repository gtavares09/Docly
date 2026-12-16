import { ChangeDetectionStrategy, Component, computed, effect, inject } from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { TreePage } from '../../core/models';
import { categoryTree } from '../../shared/category-tree';
import { Icon } from '../../shared/icon';
import { MarkdownView } from '../../shared/markdown-view';
import { plainSummary } from '../../shared/text';
import { DocsStore, METHOD_SHORT } from './docs-store';

/** Página inicial do portal: landing configurável ou redirecionamento para a primeira página. */
@Component({
  selector: 'app-docs-home',
  imports: [RouterLink, Icon, MarkdownView],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (!store.loading()) {
      @if (landing()) {
        <div class="landing">
          <section class="landing-hero">
            <h1>{{ store.project()?.name }}</h1>
            @if (store.project()?.description) {
              <p>{{ summary(store.project()!.description) }}</p>
            }
            <div class="landing-actions">
              <button class="landing-search" (click)="store.searchOpen.set(true)">
                <app-icon name="search" [size]="16" /> Buscar na documentação…
              </button>
              @if (store.project()?.ai_enabled) {
                <button class="btn" (click)="store.askOpen.set(true)"><app-icon name="sparkles" [size]="14" /> Perguntar à IA</button>
              }
            </div>
          </section>

          @if (store.project()?.landing_content) {
            <app-markdown class="landing-content" [content]="store.project()!.landing_content" [linkBase]="store.linkBase()" />
          }

          <div class="landing-sections">
            @if (store.nav()?.guides?.length) {
              <section>
                <h2>Guias</h2>
                <ul>
                  @for (c of guides().roots; track c.id) {
                    @let pages = guides().pages(c);
                    <li>
                      <a [routerLink]="[store.linkBase(), 'guides', pages[0].slug]">{{ c.title }}</a>
                      <span class="faint">{{ pages.length }} página(s)</span>
                    </li>
                  }
                </ul>
              </section>
            }
            @if (store.nav()?.reference?.length) {
              <section>
                <h2>Referência da API</h2>
                <ul>
                  @for (c of reference().roots; track c.id) {
                    @let pages = reference().pages(c);
                    <li>
                      <a [routerLink]="[store.linkBase(), 'reference', pages[0].slug]">{{ c.title }}</a>
                      <span class="landing-methods">
                        @for (m of methods(pages); track m) {
                          <span class="method {{ m }}">{{ short[m] }}</span>
                        }
                      </span>
                    </li>
                  }
                </ul>
              </section>
            }
          </div>
        </div>
      } @else if (empty()) {
        <div class="doc-empty">
          <div class="empty">
            <h3>Esta documentação ainda não tem páginas publicadas</h3>
            <p>Quando o time publicar o primeiro guia ou endpoint, ele aparece aqui.</p>
          </div>
        </div>
      }
    }
  `,
})
export class DocsHome {
  protected store = inject(DocsStore);
  private router = inject(Router);
  protected readonly short = METHOD_SHORT;
  protected readonly landing = computed(() => !!this.store.project()?.landing_enabled);
  // Só pastas com páginas chegam aqui (a API tira as vazias), então pages(c)[0] sempre existe.
  protected readonly guides = computed(() => categoryTree(this.store.nav()?.guides ?? []));
  protected readonly reference = computed(() => categoryTree(this.store.nav()?.reference ?? []));
  protected readonly summary = plainSummary;

  constructor() {
    effect(() => {
      if (this.store.loading() || !this.store.nav() || this.landing()) return;
      const target = this.store.firstPage('guides') ?? this.store.firstPage('reference');
      if (target) this.router.navigate([this.store.linkBase(), target.section, target.slug], { replaceUrl: true });
    });
  }

  protected empty() {
    return !this.store.firstPage('guides') && !this.store.firstPage('reference');
  }

  protected methods(pages: TreePage[]): string[] {
    return [...new Set(pages.filter((p) => p.kind === 'endpoint').map((p) => p.method))];
  }
}
