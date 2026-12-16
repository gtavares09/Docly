import { ChangeDetectionStrategy, Component, effect, inject, signal, untracked } from '@angular/core';
import { ApiService } from '../../core/api.service';
import { CHANGELOG_TYPES, ChangelogEntry } from '../../core/models';
import { MarkdownView } from '../../shared/markdown-view';
import { LongDatePipe, TimeAgoPipe } from '../../shared/pipes';
import { DocsStore } from './docs-store';

@Component({
  selector: 'app-changelog-page',
  imports: [MarkdownView, LongDatePipe, TimeAgoPipe],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="changelog">
      <header class="changelog-head">
        <h1 class="doc-title">Changelog</h1>
        <p class="doc-excerpt">Novidades, melhorias e mudanças da API do {{ store.project()?.name }}.</p>
      </header>
      @if (loading()) {
        <div class="skeleton" style="height:120px"></div>
      } @else {
        <ol class="timeline">
          @for (e of entries(); track e.id) {
            <li class="timeline-item">
              <div class="timeline-date">
                <time [attr.datetime]="e.created_at">{{ e.created_at | longDate }}</time>
                <span class="faint">{{ e.created_at | timeAgo }}</span>
              </div>
              <div class="timeline-body">
                <span class="tag {{ types[e.type].tone }}">{{ types[e.type].label }}</span>
                <h2>{{ e.title }}</h2>
                <app-markdown [content]="e.content" [linkBase]="store.linkBase()" />
              </div>
            </li>
          } @empty {
            <li class="empty">Nenhuma novidade publicada ainda.</li>
          }
        </ol>
      }
    </div>
  `,
})
export class ChangelogPage {
  private api = inject(ApiService);
  protected store = inject(DocsStore);
  protected readonly types = CHANGELOG_TYPES;
  protected readonly entries = signal<ChangelogEntry[]>([]);
  protected readonly loading = signal(true);

  constructor() {
    effect(() => {
      const slug = this.store.slug();
      if (!slug) return;
      untracked(async () => {
        try {
          this.entries.set(await this.api.publicChangelog(slug));
        } finally {
          this.loading.set(false);
        }
        document.title = `Changelog · ${this.store.project()?.name ?? ''}`;
      });
    });
  }
}
