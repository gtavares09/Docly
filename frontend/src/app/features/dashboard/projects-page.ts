import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { ApiService, errorMessage } from '../../core/api.service';
import { AuthService } from '../../core/auth.service';
import { HttpMethod, Project, ROLE_LABELS } from '../../core/models';
import { ToastService } from '../../core/ui.service';
import { AppTopbar } from '../../shared/app-topbar';
import { Icon } from '../../shared/icon';
import { ModalOverlay } from '../../shared/modal-overlay';
import { plainSummary } from '../../shared/text';
import { TimeAgoPipe } from '../../shared/pipes';

const METHOD_ORDER: HttpMethod[] = ['get', 'post', 'put', 'patch', 'delete'];

function slugify(v: string) {
  return v.normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
}

@Component({
  selector: 'app-projects-page',
  imports: [FormsModule, RouterLink, AppTopbar, Icon, ModalOverlay, TimeAgoPipe],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './projects-page.html',
})
export class ProjectsPage {
  protected readonly summary = plainSummary;
  private api = inject(ApiService);
  private router = inject(Router);
  private toast = inject(ToastService);
  protected auth = inject(AuthService);

  protected readonly projects = signal<Project[]>([]);
  protected readonly loading = signal(true);
  protected readonly creating = signal(false);
  protected readonly busy = signal(false);
  protected readonly error = signal('');
  protected readonly roleLabels = ROLE_LABELS;
  protected readonly methodOrder = METHOD_ORDER;
  /** Início do link público, para mostrar como fica o endereço. */
  protected readonly docsBase = `${location.origin}/docs/`;
  protected name = '';
  protected slug = '';
  protected slugTouched = false;
  private file: File | null = null;
  protected fileName = '';

  protected readonly greeting = computed(() => {
    const h = new Date().getHours();
    const first = (this.auth.user()?.name ?? '').split(' ')[0];
    const hello = h < 12 ? 'Bom dia' : h < 18 ? 'Boa tarde' : 'Boa noite';
    return first ? `${hello}, ${first}` : hello;
  });

  protected readonly totals = computed(() => {
    const list = this.projects();
    return {
      projects: list.length,
      endpoints: list.reduce((n, p) => n + (p.endpoint_count ?? 0), 0),
      guides: list.reduce((n, p) => n + (p.page_count ?? 0), 0),
    };
  });

  constructor() {
    document.title = 'Projetos · Docly';
    this.load();
  }

  private async load() {
    try {
      this.projects.set(await this.api.projects());
    } catch (e) {
      this.toast.error(errorMessage(e));
    } finally {
      this.loading.set(false);
    }
  }

  protected methodCount(p: Project, m: HttpMethod): number {
    return p.method_counts?.[m] ?? 0;
  }

  protected methodTotal(p: Project): number {
    return METHOD_ORDER.reduce((n, m) => n + this.methodCount(p, m), 0);
  }

  protected openCreate() {
    this.name = '';
    this.slug = '';
    this.slugTouched = false;
    this.file = null;
    this.fileName = '';
    this.error.set('');
    this.creating.set(true);
  }

  protected onName(v: string) {
    if (!this.slugTouched) this.slug = slugify(v);
  }

  /** O endereço só aceita letras minúsculas, números e hífens (o backend faria o mesmo ao salvar). */
  protected normalizeSlug() {
    this.slug = slugify(this.slug);
  }

  protected onFile(ev: Event) {
    this.file = (ev.target as HTMLInputElement).files?.[0] ?? null;
    this.fileName = this.file?.name ?? '';
  }

  protected async create() {
    if (!this.name.trim()) return;
    this.busy.set(true);
    this.error.set('');
    try {
      const project = await this.api.createProject({ name: this.name.trim(), slug: this.slug || undefined });
      if (this.file) {
        try {
          const res = await this.api.importSpec(project.id, { file: this.file }, { mode: 'replace' });
          this.toast.show(`${res.endpoints} endpoint(s) importado(s)`);
        } catch (e) {
          this.toast.error(`Projeto criado, mas a importação falhou: ${errorMessage(e)}`);
        }
      }
      this.creating.set(false);
      this.router.navigate(['/dashboard', project.id]);
    } catch (e) {
      this.error.set(errorMessage(e));
    } finally {
      this.busy.set(false);
    }
  }
}
