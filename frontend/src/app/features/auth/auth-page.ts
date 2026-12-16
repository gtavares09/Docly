import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router } from '@angular/router';
import { ApiService, errorMessage } from '../../core/api.service';
import { AuthService } from '../../core/auth.service';
import { AuthConfig } from '../../core/models';
import { Brand } from '../../shared/brand';
import { Icon } from '../../shared/icon';

const STREAM = [
  { method: 'get', path: '/v1/customers', query: '?segment=varejo', status: 200, ms: 38 },
  { method: 'post', path: '/v1/customers', query: '', status: 201, ms: 84 },
  { method: 'put', path: '/v1/deals/9051/stage', query: '', status: 200, ms: 61 },
  { method: 'patch', path: '/v1/customers/1842', query: '', status: 200, ms: 47 },
  { method: 'delete', path: '/v1/webhooks/wh_8f2a91', query: '', status: 204, ms: 29 },
];

@Component({
  selector: 'app-auth-page',
  imports: [FormsModule, Brand, Icon],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <main class="auth">
      <section class="auth-hero" aria-hidden="true">
        <div class="spectrum hero-spectrum"><i></i><i></i><i></i><i></i><i></i></div>
        <app-brand class="hero-brand" [size]="30" />

        <div class="hero-copy">
          <h1>Sua API explicada do jeito que desenvolvedores gostam de ler.</h1>
          <p>Guias, referência gerada do OpenAPI e um console para testar cada endpoint sem sair da página.</p>
        </div>

        <div class="stream">
          @for (r of stream; track r.method; let i = $index) {
            <div class="stream-row" [style.--i]="i">
              <span class="method solid {{ r.method }}">{{ r.method }}</span>
              <span class="stream-path">{{ r.path }}<span class="stream-query">{{ r.query }}</span></span>
              <span class="stream-status" [class.created]="r.status === 201">{{ r.status }}</span>
              <span class="stream-ms">{{ r.ms }} ms</span>
            </div>
          }
        </div>

        <ul class="hero-points">
          <li><app-icon name="upload" [size]="15" /> Importa OpenAPI 3 e Swagger 2</li>
          <li><app-icon name="play" [size]="15" /> Try It com mock server embutido</li>
          <li><app-icon name="sparkles" [size]="15" /> Assistente de IA e servidor MCP</li>
        </ul>
      </section>

      <section class="auth-main">
        <form class="auth-form" (ngSubmit)="submit()">
          <div class="mobile-brand"><app-brand [size]="30" /></div>
          <div class="auth-head">
            <h2>Boas-vindas de volta</h2>
            <p class="muted">Entre para editar e ver as documentações privadas.</p>
          </div>

          <div class="field">
            <label for="email">E-mail</label>
            <input id="email" class="input input-lg" type="email" name="email" [(ngModel)]="email" required autocomplete="email" placeholder="voce@empresa.com" />
          </div>
          <div class="field">
            <label for="password">Senha</label>
            <div class="password">
              <input
                id="password"
                class="input input-lg"
                [type]="showPassword() ? 'text' : 'password'"
                name="password"
                [(ngModel)]="password"
                required
                autocomplete="current-password"
              />
              <button type="button" class="reveal" (click)="showPassword.set(!showPassword())" [attr.aria-label]="showPassword() ? 'Ocultar senha' : 'Mostrar senha'">
                <app-icon [name]="showPassword() ? 'eye-off' : 'eye'" [size]="16" />
              </button>
            </div>
          </div>

          @if (error()) {
            <div class="error-box" role="alert">{{ error() }}</div>
          }

          <button class="btn btn-primary btn-lg submit" type="submit" [disabled]="loading()">
            @if (loading()) {
              <span class="spinner"></span>
            }
            Entrar
          </button>

          @if (config()?.demo_login) {
            <div class="demo">
              <div class="demo-text">
                <strong>Quer só dar uma olhada?</strong>
                <span>Use a conta de demonstração com um projeto pronto.</span>
              </div>
              <button type="button" class="btn btn-sm" (click)="fillDemo()">Entrar como demo</button>
            </div>
          }
        </form>
      </section>
    </main>
  `,
  styles: `
    .auth { min-height: 100vh; display: grid; grid-template-columns: minmax(0, 1.08fr) minmax(0, 1fr); background: var(--bg); }

    .auth-hero {
      position: relative; overflow: hidden; display: flex; flex-direction: column; gap: 40px;
      padding: 44px clamp(32px, 5vw, 72px) 40px; color: #e8eaf8;
      background:
        radial-gradient(circle at 1px 1px, rgb(255 255 255 / 0.07) 1px, transparent 0) 0 0 / 22px 22px,
        #12152e;
      --brand-text: #fff;
      --brand-tile: #1d2247;
    }
    .hero-spectrum { position: absolute; top: 0; left: 0; right: 0; height: 4px; }
    .hero-copy { max-width: 540px; margin-top: auto; }
    .hero-copy h1 { color: #fff; font-size: clamp(32px, 3.4vw, 46px); line-height: 1.06; letter-spacing: -0.04em; font-weight: 720; }
    .hero-copy p { margin-top: 16px; font-size: 17px; line-height: 1.6; color: #a9aed0; max-width: 460px; }

    .stream { display: flex; flex-direction: column; gap: 8px; max-width: 560px; }
    .stream-row {
      display: grid; grid-template-columns: 64px minmax(0, 1fr) auto 56px; align-items: center; gap: 12px;
      padding: 10px 14px; border-radius: 12px; background: rgb(255 255 255 / 0.045);
      border: 1px solid rgb(255 255 255 / 0.08); font-family: var(--font-mono); font-stretch: 87.5%; font-size: 12.5px;
      animation: row-in 0.5s cubic-bezier(0.2, 0.8, 0.2, 1) both; animation-delay: calc(var(--i) * 110ms + 150ms);
    }
    .stream-row:nth-child(2) { margin-left: 22px; }
    .stream-row:nth-child(3) { margin-left: 44px; }
    .stream-row:nth-child(4) { margin-left: 22px; }
    .stream-row .method { min-width: 0; }
    .stream-path { color: #fff; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .stream-query { color: #7d84b3; }
    .stream-status { color: #3fd6a2; font-weight: 650; }
    .stream-status.created { color: #8eb1ff; }
    .stream-ms { color: #6f76a3; text-align: right; }
    @keyframes row-in { from { opacity: 0; transform: translateX(-14px); } }

    .hero-points { list-style: none; margin: 0 0 auto; padding: 0; display: flex; flex-wrap: wrap; gap: 10px 22px; font-size: 13.5px; color: #b9bddb; }
    .hero-points li { display: inline-flex; align-items: center; gap: 8px; }
    .hero-points app-icon { color: #8e98ff; }

    .auth-main { display: flex; flex-direction: column; align-items: center; justify-content: center; padding: 48px 28px 24px; }
    .auth-form { width: 100%; max-width: 380px; display: flex; flex-direction: column; gap: 18px; margin: auto 0; }
    .auth-head h2 { font-size: 28px; letter-spacing: -0.035em; font-weight: 720; }
    .auth-head p { margin-top: 8px; font-size: 14.5px; }
    .input-lg { height: 44px; font-size: 15px; border-radius: 10px; }
    .password { position: relative; }
    .password .input { padding-right: 44px; }
    .reveal { position: absolute; right: 6px; top: 6px; width: 32px; height: 32px; border: 0; background: transparent; color: var(--text-faint); border-radius: 7px; cursor: pointer; display: grid; place-items: center; }
    .reveal:hover { color: var(--text); background: var(--bg-hover); }
    .submit { width: 100%; margin-top: 4px; }

    .demo { display: flex; align-items: center; gap: 12px; padding: 14px 14px 14px 16px; border-radius: 12px; border: 1px dashed var(--border-strong); background: var(--bg-subtle); }
    .demo-text { flex: 1; display: flex; flex-direction: column; font-size: 13px; color: var(--text-muted); line-height: 1.45; }
    .demo-text strong { color: var(--text); font-size: 13.5px; font-weight: 650; }
    .auth-foot { font-size: 12.5px; margin-top: 28px; }
    .mobile-brand { display: none; }

    @media (max-width: 960px) {
      .auth { grid-template-columns: 1fr; }
      .auth-hero { display: none; }
      .mobile-brand { display: block; margin-bottom: 8px; }
    }
  `,
})
export class AuthPage {
  private auth = inject(AuthService);
  private api = inject(ApiService);
  private router = inject(Router);
  private route = inject(ActivatedRoute);
  /** Se a conta de demonstração existe (só em desenvolvimento). */
  protected readonly config = signal<AuthConfig | null>(null);

  protected readonly stream = STREAM;
  protected readonly loading = signal(false);
  protected readonly error = signal('');
  protected readonly showPassword = signal(false);

  protected email = '';
  protected password = '';

  constructor() {
    document.title = 'Entrar · Docly';
    this.loadConfig();
  }

  private async loadConfig() {
    try {
      this.config.set(await this.api.authConfig());
    } catch {
      // Sem a configuração, o login continua funcionando (só não mostra o atalho da conta demo).
    }
  }

  protected fillDemo() {
    this.email = 'demo@docly.dev';
    this.password = 'docly123';
    this.submit();
  }

  protected async submit() {
    if (!this.email || !this.password) {
      this.error.set('Preencha todos os campos.');
      return;
    }
    this.loading.set(true);
    this.error.set('');
    try {
      await this.auth.login(this.email, this.password);
      const next = this.route.snapshot.queryParamMap.get('next');
      this.router.navigateByUrl(next && next.startsWith('/') ? next : '/dashboard');
    } catch (e) {
      this.error.set(errorMessage(e));
    } finally {
      this.loading.set(false);
    }
  }
}
