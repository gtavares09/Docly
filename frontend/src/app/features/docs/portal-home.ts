import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { ApiService } from '../../core/api.service';
import { PublicProjectItem } from '../../core/models';
import { ThemeService } from '../../core/ui.service';
import { Brand } from '../../shared/brand';
import { Icon } from '../../shared/icon';
import { plainSummary } from '../../shared/text';

/**
 * Página inicial do site para visitantes: as documentações públicas, sem login.
 * Com uma só documentação publicada, abre direto nela. Quem está logado vai para o painel (rota com guestGuard).
 */
@Component({
  selector: 'app-portal-home',
  imports: [RouterLink, Brand, Icon],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <main class="portal-home">
      <header class="portal-top">
        <app-brand [size]="26" />
        <span class="spacer"></span>
        <button class="btn btn-ghost btn-icon" (click)="theme.toggle()" [attr.aria-label]="theme.theme() === 'dark' ? 'Usar tema claro' : 'Usar tema escuro'">
          <app-icon [name]="theme.theme() === 'dark' ? 'sun' : 'moon'" />
        </button>
      </header>

      @if (loading()) {
        <div class="portal-loading"><span class="spinner"></span></div>
      } @else if (error()) {
        <div class="empty portal-empty">
          <h3>Não foi possível carregar as documentações</h3>
          <p>Tente de novo em alguns instantes.</p>
        </div>
      } @else if (!projects().length) {
        <div class="empty portal-empty">
          <h3>Nenhuma documentação publicada ainda</h3>
          <p>Quando uma documentação for publicada, ela aparece aqui.</p>
        </div>
      } @else {
        <section class="portal-list">
          <h1>Documentações</h1>
          <div class="portal-grid">
            @for (p of projects(); track p.slug) {
              <a class="portal-card" [routerLink]="['/docs', p.slug]" [style.--pc]="p.primary_color">
                <span class="portal-tile">
                  @if (p.logo_url) {
                    <img [src]="p.logo_url" alt="" />
                  } @else {
                    {{ p.name.charAt(0) }}
                  }
                </span>
                <strong>{{ p.name }}</strong>
                <span class="muted">{{ summary(p.description) || 'Documentação da API' }}</span>
              </a>
            }
          </div>
        </section>
      }
    </main>
  `,
  styles: `
    .portal-home { min-height: 100vh; display: flex; flex-direction: column; background: var(--bg-subtle); }
    .portal-top { display: flex; align-items: center; gap: 12px; padding: 18px clamp(16px, 4vw, 40px); }
    .portal-top .spacer { flex: 1; }
    .portal-loading { flex: 1; display: grid; place-items: center; }
    .portal-empty { margin: auto; max-width: 420px; padding: 24px; }
    .portal-list { width: 100%; max-width: 1040px; margin: 0 auto; padding: 32px clamp(16px, 4vw, 40px) 64px; }
    .portal-list h1 { font-size: 30px; letter-spacing: -0.035em; margin-bottom: 24px; }
    .portal-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 16px; }
    .portal-card {
      display: flex; flex-direction: column; gap: 8px; padding: 22px; border-radius: 16px; text-decoration: none; color: inherit;
      background: var(--bg); border: 1px solid var(--border); box-shadow: var(--shadow-card);
      transition: border-color 0.15s, transform 0.15s;
    }
    .portal-card:hover { border-color: var(--pc, var(--accent)); transform: translateY(-2px); }
    .portal-card strong { font-size: 17px; letter-spacing: -0.02em; }
    .portal-card .muted { font-size: 14px; line-height: 1.5; display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; }
    .portal-tile {
      width: 44px; height: 44px; border-radius: 12px; display: grid; place-items: center; margin-bottom: 6px;
      background: var(--pc, var(--accent)); color: #fff; font-weight: 700; font-size: 18px; overflow: hidden;
    }
    .portal-tile img { width: 100%; height: 100%; object-fit: cover; }
  `,
})
export class PortalHome {
  private api = inject(ApiService);
  private router = inject(Router);
  protected theme = inject(ThemeService);

  protected readonly projects = signal<PublicProjectItem[]>([]);
  protected readonly loading = signal(true);
  protected readonly error = signal(false);
  protected readonly summary = plainSummary;

  constructor() {
    document.title = 'Documentações';
    this.load();
  }

  private async load() {
    try {
      const list = await this.api.publicProjects();
      if (list.length === 1) {
        // Uma documentação só: o visitante já cai nela.
        this.router.navigate(['/docs', list[0].slug], { replaceUrl: true });
        return;
      }
      this.projects.set(list);
    } catch {
      this.error.set(true);
    } finally {
      this.loading.set(false);
    }
  }
}
