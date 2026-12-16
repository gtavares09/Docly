import { ChangeDetectionStrategy, Component, effect, inject, signal, untracked } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ApiService, errorMessage } from '../../core/api.service';
import { CHANGELOG_TYPES, ChangelogEntry, ChangelogType } from '../../core/models';
import { ToastService } from '../../core/ui.service';
import { Icon } from '../../shared/icon';
import { LongDatePipe } from '../../shared/pipes';
import { AdminStore } from './admin-store';
import { MdEditor } from './md-editor';

interface Draft {
  id: number | null;
  title: string;
  type: ChangelogType;
  content: string;
  hidden: boolean;
}

@Component({
  selector: 'app-changelog-admin',
  imports: [FormsModule, Icon, MdEditor, LongDatePipe],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="admin-pad">
      <div class="page-head">
        <div>
          <h1>Changelog</h1>
          <p class="muted">Comunique novidades e mudanças da API. As entradas aparecem na aba Changelog da documentação.</p>
        </div>
        @if (!draft()) {
          <button class="btn btn-primary" (click)="startNew()"><app-icon name="plus" [size]="14" /> Nova entrada</button>
        }
      </div>

      @if (draft(); as d) {
        <section class="settings-section changelog-editor">
          <div class="cl-head">
            <input class="title-input small" [(ngModel)]="d.title" placeholder="Título da novidade" aria-label="Título" />
            <select class="select" [(ngModel)]="d.type" aria-label="Tipo">
              @for (t of typeKeys; track t) {
                <option [value]="t">{{ types[t].label }}</option>
              }
            </select>
          </div>
          <app-md-editor [(value)]="d.content" placeholder="Descreva o que mudou e o que o desenvolvedor precisa fazer…" />
          <div class="row">
            <label class="switch"><input type="checkbox" [checked]="!d.hidden" (change)="d.hidden = !d.hidden" /> {{ d.hidden ? 'Rascunho (oculto)' : 'Publicado' }}</label>
            <span class="spacer"></span>
            <button class="btn" (click)="draft.set(null)">Cancelar</button>
            <button class="btn btn-primary" (click)="save()" [disabled]="busy() || !d.title.trim()">{{ d.id ? 'Salvar alterações' : 'Publicar entrada' }}</button>
          </div>
        </section>
      }

      <ul class="cl-list">
        @for (e of entries(); track e.id) {
          <li class="cl-item">
            <div class="cl-meta">
              <span class="tag {{ types[e.type].tone }}">{{ types[e.type].label }}</span>
              <span class="faint">{{ e.created_at | longDate }}</span>
              @if (e.hidden) {
                <span class="tag">Rascunho</span>
              }
            </div>
            <strong class="cl-title">{{ e.title }}</strong>
            <span class="spacer"></span>
            <button class="btn btn-sm btn-ghost" (click)="edit(e)"><app-icon name="pencil" [size]="14" /> Editar</button>
            <button class="btn btn-sm btn-ghost btn-icon" (click)="remove(e)" aria-label="Excluir entrada"><app-icon name="trash" [size]="14" /></button>
          </li>
        } @empty {
          @if (!draft()) {
            <li class="empty">
              <h3>Nenhuma novidade publicada</h3>
              <p>Avise os desenvolvedores sobre endpoints novos, mudanças e descontinuações.</p>
              <button class="btn btn-primary" (click)="startNew()">Escrever a primeira entrada</button>
            </li>
          }
        }
      </ul>
    </div>
  `,
})
export class ChangelogAdmin {
  private api = inject(ApiService);
  private toast = inject(ToastService);
  protected store = inject(AdminStore);

  protected readonly types = CHANGELOG_TYPES;
  protected readonly typeKeys = Object.keys(CHANGELOG_TYPES) as ChangelogType[];
  protected readonly entries = signal<ChangelogEntry[]>([]);
  protected readonly draft = signal<Draft | null>(null);
  protected readonly busy = signal(false);

  constructor() {
    this.store.activePageId.set(null);
    effect(() => {
      const p = this.store.project();
      if (p) untracked(() => this.load());
    });
  }

  private async load() {
    this.entries.set(await this.api.changelog(this.store.project()!.id));
  }

  protected startNew() {
    this.draft.set({ id: null, title: '', type: 'added', content: '', hidden: false });
  }

  protected edit(e: ChangelogEntry) {
    this.draft.set({ id: e.id, title: e.title, type: e.type, content: e.content, hidden: e.hidden });
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  protected async save() {
    const d = this.draft();
    if (!d) return;
    this.busy.set(true);
    try {
      const data = { title: d.title, type: d.type, content: d.content, hidden: d.hidden };
      if (d.id) await this.api.updateChangelog(d.id, data);
      else await this.api.createChangelog(this.store.project()!.id, data);
      this.draft.set(null);
      await this.load();
      this.toast.show(d.id ? 'Entrada atualizada' : 'Entrada publicada');
    } catch (e) {
      this.toast.error(errorMessage(e));
    } finally {
      this.busy.set(false);
    }
  }

  protected async remove(e: ChangelogEntry) {
    if (!confirm(`Excluir "${e.title}"?`)) return;
    try {
      await this.api.deleteChangelog(e.id);
      await this.load();
      this.toast.show('Entrada excluída');
    } catch (err) {
      this.toast.error(errorMessage(err));
    }
  }
}
