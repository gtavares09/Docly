import { ChangeDetectionStrategy, Component, computed, effect, inject, signal, untracked } from '@angular/core';
import { RouterLink } from '@angular/router';
import { ApiService } from '../../core/api.service';
import { ProjectStats, QualityReport } from '../../core/models';
import { Icon } from '../../shared/icon';
import { TimeAgoPipe } from '../../shared/pipes';
import { plainSummary } from '../../shared/text';
import { METHOD_SHORT } from '../docs/docs-store';
import { AdminStore } from './admin-store';

@Component({
  selector: 'app-overview-page',
  imports: [RouterLink, Icon, TimeAgoPipe],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="admin-pad">
      @if (store.project(); as pr) {
        <div class="overview-hero">
          <span class="project-chip" [style.background]="pr.primary_color" [style.box-shadow]="'0 12px 26px -12px ' + pr.primary_color">{{ pr.name.charAt(0) }}</span>
          <div>
            <h1>{{ pr.name }}</h1>
            <p>{{ summary(pr.description) || 'Sem descrição. Adicione uma em Configurações.' }}</p>
          </div>
          <div class="overview-actions">
            @if (store.canEdit()) {
              <a class="btn" routerLink="import"><app-icon name="upload" [size]="14" /> Importar OpenAPI ou Postman</a>
            }
            <a class="btn btn-primary" [href]="store.docsUrl()" target="_blank" rel="noopener"><app-icon name="external" [size]="14" /> Abrir documentação</a>
          </div>
        </div>
      }

      @if (stats(); as s) {
        <dl class="stat-strip">
          <div><dt>Guias</dt><dd>{{ s.guides }}</dd></div>
          <div><dt>Endpoints</dt><dd>{{ s.endpoints }}</dd></div>
          <div><dt>Visualizações</dt><dd>{{ s.views }}</dd></div>
          <div>
            <dt>Aprovação das páginas</dt>
            <dd>
              @if (s.helpful_yes + s.helpful_no) {
                {{ approval() }}%
                <span class="faint stat-sub">{{ s.helpful_yes }} sim, {{ s.helpful_no }} não</span>
              } @else {
                <span class="faint stat-sub">Sem votos ainda</span>
              }
            </dd>
          </div>
        </dl>

        @if (s.hidden) {
          <p class="inline-note"><app-icon name="eye-off" [size]="14" /> {{ s.hidden }} página(s) oculta(s), uma a uma ou numa pasta oculta. Publique pelo editor ou pelo menu ⋮ da pasta quando estiverem prontas.</p>
        }

        <div class="overview-grid">
          <section class="panel quality-panel">
            <div class="panel-head">
              <h2>Qualidade da documentação</h2>
              <span class="faint small">v{{ store.version()?.name }}</span>
            </div>
            @if (quality(); as q) {
              <div class="quality-score">
                <div class="score-ring" [style.--score]="q.score" [class.good]="q.score >= 85" [class.mid]="q.score >= 60 && q.score < 85">
                  <span class="score-num">{{ q.score }}</span>
                </div>
                <div class="score-side">
                  <strong>{{ q.score >= 85 ? 'Documentação em ótimo estado' : q.score >= 60 ? 'Bom, com pontos a melhorar' : 'Precisa de atenção' }}</strong>
                  <div class="score-counts">
                    <span class="tag" [class.danger]="q.errors">{{ q.errors }} erro(s)</span>
                    <span class="tag" [class.warn]="q.warnings">{{ q.warnings }} alerta(s)</span>
                    <span class="tag" [class.info]="q.infos">{{ q.infos }} sugestão(ões)</span>
                  </div>
                </div>
              </div>
              <ul class="issue-list">
                @for (i of (showAllIssues() ? q.issues : q.issues.slice(0, 6)); track $index) {
                  <li>
                    <span class="sev {{ i.severity }}">{{ sevLabel[i.severity] }}</span>
                    <a [routerLink]="['pages', i.page_id]">{{ i.page_title }}</a>
                    <span class="issue-msg">{{ i.message }}</span>
                  </li>
                } @empty {
                  <li class="faint">Nada a corrigir. Tudo documentado.</li>
                }
              </ul>
              @if (q.issues.length > 6) {
                <button class="link-btn" (click)="showAllIssues.set(!showAllIssues())">{{ showAllIssues() ? 'Mostrar menos' : 'Ver todos os ' + q.issues.length + ' itens' }}</button>
              }
            } @else {
              <div class="skeleton" style="height:80px"></div>
            }
          </section>

          <section class="panel">
            <div class="panel-head">
              <h2>O que os leitores buscam</h2>
              <span class="faint small">últimos 30 dias</span>
            </div>
            @if (s.top_searches.length) {
              <ul class="search-stats">
                @for (q of s.top_searches; track q.query) {
                  <li><span class="mono">{{ q.query }}</span><span class="faint">{{ q.count }}×</span></li>
                }
              </ul>
            } @else {
              <p class="faint">As buscas feitas no portal aparecem aqui.</p>
            }
            @if (s.failed_searches.length) {
              <h3 class="sub-title">Buscas sem resultado <span class="faint">(conteúdo que falta)</span></h3>
              <ul class="search-stats failed">
                @for (q of s.failed_searches; track q.query) {
                  <li><span class="mono">{{ q.query }}</span><span class="faint">{{ q.count }}×</span></li>
                }
              </ul>
            }
            @if (s.ai_questions) {
              <p class="faint small ai-count"><app-icon name="sparkles" [size]="12" /> {{ s.ai_questions }} pergunta(s) feitas à IA no período.</p>
            }
          </section>

          <section class="panel">
            <h2>Páginas mais vistas</h2>
            @if (s.top_pages.length) {
              <ol class="rank">
                @for (p of s.top_pages; track p.id) {
                  <li>
                    <a [routerLink]="['pages', p.id]">
                      @if (p.kind === 'endpoint') {
                        <span class="method {{ p.method }}">{{ short[p.method] }}</span>
                      } @else {
                        <app-icon name="file" [size]="14" class="faint" />
                      }
                      <span class="rank-title">{{ p.title }}</span>
                    </a>
                    <span class="rank-bar"><span [style.width.%]="(p.views / maxViews()) * 100"></span></span>
                    <span class="rank-num">{{ p.views }}</span>
                  </li>
                }
              </ol>
            } @else {
              <p class="faint">As visualizações aparecem aqui quando leitores abrirem a documentação (suas próprias visitas não contam).</p>
            }
          </section>

          <section class="panel">
            <h2>Comentários dos leitores</h2>
            @if (s.recent_feedback.length) {
              <ul class="feedback-list">
                @for (f of s.recent_feedback; track f.id) {
                  <li>
                    <span class="fb-icon" [class.yes]="f.helpful"><app-icon [name]="f.helpful ? 'thumbs-up' : 'thumbs-down'" [size]="13" /></span>
                    <div>
                      <a [routerLink]="['pages', f.page_id]">{{ f.page_title }}</a>
                      <span class="faint small"> {{ f.created_at | timeAgo }}</span>
                      @if (f.comment) {
                        <p>{{ f.comment }}</p>
                      }
                    </div>
                  </li>
                }
              </ul>
            } @else {
              <p class="faint">Ninguém avaliou páginas ainda. Cada página tem "Esta página ajudou?" no rodapé.</p>
            }
          </section>
        </div>

        @if (!store.project()?.base_url || !s.endpoints || !s.changelog) {
        <section class="panel quick">
          <h2>Próximos passos</h2>
          <ul class="checklist">
            <li [class.done]="!!store.project()?.base_url">
              <app-icon [name]="store.project()?.base_url ? 'check' : 'chevron-right'" [size]="14" />
              <a routerLink="settings">Configure a URL base e a autenticação</a> para o botão Try It funcionar.
            </li>
            <li [class.done]="s.endpoints > 0">
              <app-icon [name]="s.endpoints > 0 ? 'check' : 'chevron-right'" [size]="14" />
              <a routerLink="import">Importe seu arquivo OpenAPI</a> ou crie endpoints manualmente.
            </li>
            <li [class.done]="s.changelog > 0">
              <app-icon [name]="s.changelog > 0 ? 'check' : 'chevron-right'" [size]="14" />
              <a routerLink="changelog">Publique a primeira novidade</a> no changelog.
            </li>
          </ul>
        </section>
        }
      } @else {
        <div class="skeleton" style="height:96px;margin-top:24px"></div>
      }
    </div>
  `,
})
export class OverviewPage {
  /** A descrição pode ter vindo em markdown de uma importação: aqui vai só o primeiro parágrafo, em texto. */
  protected readonly summary = plainSummary;
  private api = inject(ApiService);
  protected store = inject(AdminStore);
  protected readonly short = METHOD_SHORT;
  protected readonly stats = signal<ProjectStats | null>(null);
  protected readonly quality = signal<QualityReport | null>(null);
  protected readonly showAllIssues = signal(false);
  protected readonly sevLabel = { error: 'Erro', warning: 'Alerta', info: 'Sugestão' };
  protected readonly approval = computed(() => {
    const s = this.stats();
    const total = (s?.helpful_yes ?? 0) + (s?.helpful_no ?? 0);
    return total ? Math.round(((s?.helpful_yes ?? 0) / total) * 100) : 0;
  });
  protected readonly maxViews = computed(() => Math.max(1, ...(this.stats()?.top_pages.map((p) => p.views) ?? [1])));

  constructor() {
    this.store.activePageId.set(null);
    effect(() => {
      const p = this.store.project();
      this.store.tree();
      const versionId = this.store.versionId();
      if (p)
        untracked(async () => {
          const [stats, quality] = await Promise.all([this.api.stats(p.id), this.api.quality(p.id, versionId)]);
          this.stats.set(stats);
          this.quality.set(quality);
        });
    });
  }
}
