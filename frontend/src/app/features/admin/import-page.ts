import { DatePipe } from '@angular/common';
import { ChangeDetectionStrategy, Component, computed, effect, inject, signal, untracked } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { ApiService, errorMessage } from '../../core/api.service';
import { ImportResult, ServerEnv, SpecDiff } from '../../core/models';
import { ToastService, copyText } from '../../core/ui.service';
import { Icon } from '../../shared/icon';
import { InlineMdPipe } from '../../shared/pipes';
import { postmanEnvironment } from '../../shared/request-tools';
import { AdminStore } from './admin-store';

const RULES_PLACEHOLDER = `# Exemplos
/v1/super-admin
POST /v1/service/token/
/v1/*/debug/
tag:Interno`;

const normalizeRules = (text: string) =>
  text
    .split('\n')
    .map((l) => l.trim())
    .filter((l) => l && !l.startsWith('#'));

@Component({
  selector: 'app-import-page',
  imports: [FormsModule, RouterLink, DatePipe, Icon, InlineMdPipe],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './import-page.html',
})
export class ImportPage {
  private api = inject(ApiService);
  private toast = inject(ToastService);
  protected store = inject(AdminStore);

  protected readonly origin = location.origin;
  protected readonly rulesPlaceholder = RULES_PLACEHOLDER;
  protected readonly source = signal<'file' | 'url' | 'paste'>('file');
  protected readonly file = signal<File | null>(null);
  protected readonly dragOver = signal(false);
  protected readonly busy = signal(false);
  protected readonly previewing = signal(false);
  protected readonly error = signal('');
  protected readonly result = signal<ImportResult | null>(null);
  protected readonly copied = signal('');
  protected url = '';
  protected content = '';
  protected mode: 'sync' | 'merge' | 'replace' = 'sync';
  protected createChangelog = true;

  // regras de exclusão
  protected readonly rules = computed(() => this.store.project()?.import_exclude ?? []);
  protected readonly rulesText = signal('');
  protected readonly newHidden = signal(false);
  protected readonly savingRules = signal(false);
  protected readonly rulesDirty = computed(() => {
    const p = this.store.project();
    if (!p) return false;
    return normalizeRules(this.rulesText()).join('\n') !== (p.import_exclude ?? []).join('\n') || this.newHidden() !== p.import_new_hidden;
  });

  // revisão de endpoints novos
  protected readonly pendingReview = signal<number[]>([]);
  protected readonly publishing = signal(false);

  // CI
  protected readonly newKey = signal('');
  protected readonly keyBusy = signal(false);
  protected readonly ciTab = signal<'actions' | 'curl'>('actions');
  protected readonly ciCurl = computed(
    () => `curl -fsS -X POST "${this.origin}/api/sync/${this.store.project()?.slug}" \\
  -H "Authorization: Bearer $DOCLY_SYNC_KEY" \\
  --data-binary @openapi.yaml`,
  );
  protected readonly ciActions = computed(
    () => `# .github/workflows/docs.yml (no repositório da API)
name: Documentação
on:
  push:
    branches: [main]
jobs:
  docly:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - run: pip install -r requirements.txt
      - name: Gerar a especificação
        # Gerar o schema não conecta no banco: se o settings exige variáveis, valores falsos bastam.
        run: python manage.py spectacular --file openapi.yaml
        env:
          DJANGO_SECRET_KEY: gerar-schema
          JWT_SIGNING_KEY: gerar-schema
      - name: Enviar para o Docly
        run: |
          curl -fsS -X POST "${this.origin}/api/sync/${this.store.project()?.slug}" \\
            -H "Authorization: Bearer \${{ secrets.DOCLY_SYNC_KEY }}" \\
            --data-binary @openapi.yaml`,
  );

  protected readonly envs = computed<ServerEnv[]>(() => {
    const p = this.store.project();
    if (!p) return [];
    return [...(p.base_url ? [{ name: 'Principal', url: p.base_url }] : []), ...(p.servers ?? [])];
  });

  constructor() {
    this.store.activePageId.set(null);
    // Carrega as regras salvas quando o projeto chega (ou quando troca de projeto).
    let loadedFor: number | null = null;
    effect(() => {
      const p = this.store.project();
      if (!p || p.id === loadedFor) return;
      loadedFor = p.id;
      untracked(() => {
        this.rulesText.set((p.import_exclude ?? []).join('\n'));
        this.newHidden.set(p.import_new_hidden);
      });
    });
  }

  protected publicBase() {
    return `/api/public/projects/${this.store.project()?.slug}`;
  }

  protected canRun() {
    const s = this.source();
    return (s === 'file' && !!this.file()) || (s === 'url' && !!this.url.trim()) || (s === 'paste' && !!this.content.trim());
  }

  protected onFile(ev: Event) {
    const input = ev.target as HTMLInputElement;
    this.file.set(input.files?.[0] ?? null);
  }

  protected onDrop(ev: DragEvent) {
    ev.preventDefault();
    this.dragOver.set(false);
    const f = ev.dataTransfer?.files?.[0];
    if (f) this.file.set(f);
  }

  protected scrollTo(id: string) {
    document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  protected async run(dryRun: boolean) {
    const p = this.store.project();
    if (!p || !this.canRun()) return;
    if (!dryRun && this.mode === 'replace' && !confirm('Substituir a referência desta versão? Categorias e endpoints existentes serão apagados.')) return;
    this.busy.set(true);
    this.previewing.set(dryRun);
    this.error.set('');
    try {
      const s = this.source();
      const res = await this.api.importSpec(
        p.id,
        s === 'file' ? { file: this.file()! } : s === 'url' ? { url: this.url.trim() } : { content: this.content },
        { mode: this.mode, versionId: this.store.versionId(), createChangelog: this.createChangelog, dryRun },
      );
      this.result.set(res);
      if (!dryRun) {
        this.pendingReview.set(res.new_hidden_ids ?? []);
        await Promise.all([this.store.reloadTree(), this.store.reloadProject()]);
        this.store.section.set('reference');
        this.toast.show(`${res.endpoints} endpoint(s) novo(s), ${res.updated} atualizado(s)`);
      }
    } catch (e) {
      this.result.set(null);
      this.error.set(errorMessage(e, 'Não foi possível importar a especificação.'));
    } finally {
      this.busy.set(false);
    }
  }

  protected async publishNew() {
    const p = this.store.project();
    const ids = this.pendingReview();
    if (!p || !ids.length) return;
    this.publishing.set(true);
    try {
      await this.api.setPagesVisibility(p.id, ids, false);
      this.pendingReview.set([]);
      await this.store.reloadTree();
      this.toast.show(`${ids.length} endpoint(s) publicados.`);
    } catch (e) {
      this.toast.error(errorMessage(e));
    } finally {
      this.publishing.set(false);
    }
  }

  // ---------------------------------------------------------------- regras
  /** Área da rota: /v1/super-admin/accounts/ -> /v1/super-admin (com prefixo de versão), /admin/x -> /admin. */
  protected parentPrefix(path: string): string | null {
    const segs = path.split('/').filter(Boolean);
    const take = /^(v\d+|api)$/i.test(segs[0] ?? '') ? 2 : 1;
    if (segs.length <= take || segs.slice(0, take).some((s) => s.startsWith('{'))) return null;
    return '/' + segs.slice(0, take).join('/');
  }

  protected async addRule(rule: string) {
    const current = normalizeRules(this.rulesText());
    if (!current.includes(rule)) this.rulesText.set([...current, rule].join('\n'));
    await this.saveRules();
    // Se estava pré-visualizando, mostra de novo já com a regra aplicada.
    if (this.result()?.dry_run) await this.run(true);
  }

  protected async saveRules() {
    const p = this.store.project();
    if (!p) return;
    this.savingRules.set(true);
    try {
      const updated = await this.api.updateProject(p.id, { import_exclude: normalizeRules(this.rulesText()), import_new_hidden: this.newHidden() });
      this.store.project.set(updated);
      this.rulesText.set(updated.import_exclude.join('\n'));
      this.toast.show('Regras salvas. Valem para a próxima importação ou sincronização.');
    } catch (e) {
      this.toast.error(errorMessage(e, 'Não foi possível salvar as regras.'));
    } finally {
      this.savingRules.set(false);
    }
  }

  // ---------------------------------------------------------------- CI
  protected async createKey() {
    const p = this.store.project();
    if (!p) return;
    if (p.sync_key_hint && !confirm('Gerar uma nova chave? A chave atual para de funcionar e o CI precisa ser atualizado.')) return;
    this.keyBusy.set(true);
    try {
      const res = await this.api.createSyncKey(p.id);
      this.newKey.set(res.key);
      await this.store.reloadProject();
    } catch (e) {
      this.toast.error(errorMessage(e));
    } finally {
      this.keyBusy.set(false);
    }
  }

  protected async revokeKey() {
    const p = this.store.project();
    if (!p || !confirm('Revogar a chave? O CI deixa de conseguir atualizar a documentação.')) return;
    this.keyBusy.set(true);
    try {
      await this.api.revokeSyncKey(p.id);
      this.newKey.set('');
      await this.store.reloadProject();
      this.toast.show('Chave revogada.');
    } catch (e) {
      this.toast.error(errorMessage(e));
    } finally {
      this.keyBusy.set(false);
    }
  }

  protected async copy(text: string, tag: string) {
    if (await copyText(text)) {
      this.copied.set(tag);
      setTimeout(() => this.copied.set(''), 1500);
    }
  }

  // ---------------------------------------------------------------- exportar
  private fileBase() {
    return `${this.store.project()?.slug}-${this.store.version()?.slug ?? 'v'}`;
  }

  protected async download(format: 'json' | 'yaml') {
    const p = this.store.project();
    if (!p) return;
    try {
      if (format === 'yaml') this.save(await this.api.exportSpecYaml(p.id, this.store.versionId()), `${this.fileBase()}-openapi.yaml`, 'application/yaml');
      else this.save(JSON.stringify(await this.api.exportSpec(p.id, this.store.versionId()), null, 2), `${this.fileBase()}-openapi.json`);
    } catch (e) {
      this.toast.error(errorMessage(e));
    }
  }

  protected async downloadPostman() {
    const p = this.store.project();
    if (!p) return;
    try {
      this.save(JSON.stringify(await this.api.exportPostman(p.id, this.store.versionId()), null, 2), `${this.fileBase()}.postman_collection.json`);
    } catch (e) {
      this.toast.error(errorMessage(e));
    }
  }

  protected downloadPostmanEnv(name: string, url: string) {
    const p = this.store.project();
    if (!p) return;
    const text = postmanEnvironment({ name: `${p.name} · ${name}`, baseUrl: url, auth: { type: p.auth_type, name: p.auth_name, in: p.auth_in } });
    this.save(text, `${p.slug}-${name.toLowerCase().replace(/[^a-z0-9]+/g, '-')}.postman_environment.json`);
  }

  private save(text: string, filename: string, type = 'application/json') {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([text], { type }));
    a.download = filename;
    a.click();
    URL.revokeObjectURL(a.href);
  }

  protected breaking(d: SpecDiff): number {
    return [...d.removed, ...d.changed].filter((c) => c.breaking).length;
  }
}
