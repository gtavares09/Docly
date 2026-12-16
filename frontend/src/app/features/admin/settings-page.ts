import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { ApiService, errorMessage } from '../../core/api.service';
import { AuthType, Project } from '../../core/models';
import { ToastService, copyText } from '../../core/ui.service';
import { Icon } from '../../shared/icon';
import { SNIPPET_LANGS } from '../../shared/snippets';
import { AdminStore } from './admin-store';
import { MdEditor } from './md-editor';

const PRESETS = ['#2F5BEA', '#0F8A5F', '#7C4DDB', '#D9480F', '#C2255C', '#0B7285', '#1F2937'];
type Tab = 'general' | 'portal' | 'api' | 'integrations';

@Component({
  selector: 'app-settings-page',
  imports: [FormsModule, Icon, MdEditor],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './settings-page.html',
})
export class SettingsPage {
  private api = inject(ApiService);
  private toast = inject(ToastService);
  private router = inject(Router);
  protected store = inject(AdminStore);

  protected readonly presets = PRESETS;
  protected readonly langs = SNIPPET_LANGS;
  protected readonly origin = location.origin;
  protected readonly saving = signal(false);
  protected readonly form = signal<Project | null>(null);
  protected readonly tab = signal<Tab>('general');
  protected readonly copied = signal('');

  protected readonly readonly = computed(() => !this.store.canAdmin());
  protected readonly mcpUrl = computed(() => `${this.origin}/mcp/${this.store.project()?.slug}`);
  protected readonly publicApi = computed(() => `${this.origin}/api/public/projects/${this.store.project()?.slug}`);
  protected readonly mcpConfig = computed(() =>
    JSON.stringify({ mcpServers: { [`${this.store.project()?.slug}-docs`]: { type: 'http', url: this.mcpUrl() } } }, null, 2),
  );

  constructor() {
    this.store.activePageId.set(null);
    const p = this.store.project();
    if (p) this.form.set(this.clone(p));
  }

  private clone(p: Project): Project {
    return {
      ...p,
      languages: [...(p.languages ?? [])],
      footer_links: (p.footer_links ?? []).map((l) => ({ ...l })),
      servers: (p.servers ?? []).map((s) => ({ ...s })),
    };
  }

  protected mockUrl() {
    return `http://localhost:8000/api/mock/${this.store.project()?.slug}`;
  }

  protected useMock() {
    const f = this.form();
    if (f) this.form.set({ ...f, base_url: this.mockUrl() });
  }

  protected onAuthType(t: AuthType) {
    const f = this.form();
    if (f && t === 'apiKey' && (!f.auth_name || f.auth_name === 'Authorization')) f.auth_name = 'x-api-key';
  }

  protected toggleLang(id: string) {
    const f = this.form();
    if (!f) return;
    f.languages = f.languages.includes(id) ? f.languages.filter((l) => l !== id) : [...f.languages, id];
    this.form.set({ ...f });
  }

  protected addFooterLink() {
    const f = this.form();
    if (f) this.form.set({ ...f, footer_links: [...f.footer_links, { label: '', url: 'https://' }] });
  }

  protected addServer() {
    const f = this.form();
    if (f) this.form.set({ ...f, servers: [...f.servers, { name: '', url: 'https://' }] });
  }

  protected removeServer(i: number) {
    const f = this.form();
    if (f) this.form.set({ ...f, servers: f.servers.filter((_, idx) => idx !== i) });
  }

  protected removeFooterLink(i: number) {
    const f = this.form();
    if (f) this.form.set({ ...f, footer_links: f.footer_links.filter((_, idx) => idx !== i) });
  }

  protected async uploadLogo(ev: Event) {
    const input = ev.target as HTMLInputElement;
    const file = input.files?.[0];
    input.value = '';
    const f = this.form();
    if (!file || !f) return;
    try {
      const res = await this.api.upload(file);
      this.form.set({ ...f, logo_url: res.url });
    } catch (e) {
      this.toast.error(errorMessage(e, 'Falha ao enviar o logo.'));
    }
  }

  protected async save() {
    const f = this.form();
    if (!f || this.readonly()) return;
    this.saving.set(true);
    try {
      const updated = await this.api.updateProject(f.id, {
        name: f.name, slug: f.slug, description: f.description, is_public: f.is_public, primary_color: f.primary_color,
        logo_url: f.logo_url, base_url: f.base_url, auth_type: f.auth_type, auth_name: f.auth_name, auth_in: f.auth_in,
        languages: f.languages, announcement: f.announcement, announcement_link: f.announcement_link,
        landing_enabled: f.landing_enabled, landing_content: f.landing_content, custom_css: f.custom_css,
        support_url: f.support_url, footer_links: f.footer_links.filter((l) => l.label.trim() && l.url.trim()), ai_enabled: f.ai_enabled,
        servers: f.servers
          .map((s) => ({ name: s.name.trim(), url: s.url.trim().replace(/\/+$/, '') }))
          .filter((s) => s.name && /^https?:\/\/[^/]+/.test(s.url)),
      });
      this.store.project.set(updated);
      this.form.set(this.clone(updated));
      this.toast.show('Configurações salvas');
    } catch (e) {
      this.toast.error(errorMessage(e));
    } finally {
      this.saving.set(false);
    }
  }

  protected async copy(text: string, tag: string) {
    if (await copyText(text)) {
      this.copied.set(tag);
      setTimeout(() => this.copied.set(''), 1400);
    }
  }

  protected async deleteProject() {
    const p = this.store.project();
    if (!p) return;
    const typed = prompt(`Para confirmar, digite o endereço do projeto: ${p.slug}`);
    if (typed !== p.slug) {
      if (typed !== null) this.toast.error('O endereço digitado não confere. Nada foi excluído.');
      return;
    }
    try {
      await this.api.deleteProject(p.id);
      this.toast.show('Projeto excluído');
      this.router.navigateByUrl('/dashboard');
    } catch (e) {
      this.toast.error(errorMessage(e));
    }
  }
}
