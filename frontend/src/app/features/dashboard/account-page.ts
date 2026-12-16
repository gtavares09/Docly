import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { ApiService, errorMessage } from '../../core/api.service';
import { AuthService } from '../../core/auth.service';
import { ToastService } from '../../core/ui.service';
import { AppTopbar } from '../../shared/app-topbar';
import { Icon } from '../../shared/icon';

@Component({
  selector: 'app-account-page',
  imports: [FormsModule, RouterLink, AppTopbar, Icon],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <app-topbar />
    <main class="dash narrow-dash">
      <a routerLink="/dashboard" class="back-link"><app-icon name="arrow-left" [size]="14" /> Projetos</a>
      <div class="account-head">
        <span class="avatar-circle xl">{{ (auth.user()?.name || '?').charAt(0) }}</span>
        <div>
          <h1>{{ auth.user()?.name }}</h1>
          <p class="muted">{{ auth.user()?.email }}</p>
        </div>
      </div>

      <form class="panel-form" (ngSubmit)="saveName()">
        <h2>Perfil</h2>
        <div class="field">
          <label for="a-name">Nome</label>
          <input id="a-name" class="input" name="name" [(ngModel)]="name" required maxlength="120" autocomplete="name" />
          <span class="hint">Aparece no histórico de alterações das páginas.</span>
        </div>
        <button class="btn btn-primary" type="submit" [disabled]="busy() || !name.trim()">Salvar nome</button>
      </form>

      <form class="panel-form" (ngSubmit)="savePassword()">
        <h2>Senha</h2>
        <div class="field">
          <label for="a-cur">Senha atual</label>
          <input id="a-cur" class="input" type="password" name="cur" [(ngModel)]="current" autocomplete="current-password" />
        </div>
        <div class="field">
          <label for="a-new">Nova senha</label>
          <input id="a-new" class="input" type="password" name="new" [(ngModel)]="next" minlength="8" autocomplete="new-password" />
          <span class="hint">Mínimo de 8 caracteres.</span>
        </div>
        <button class="btn" type="submit" [disabled]="busy() || !current || next.length < 8">Trocar senha</button>
      </form>
    </main>
  `,
})
export class AccountPage {
  private api = inject(ApiService);
  private toast = inject(ToastService);
  protected auth = inject(AuthService);
  protected readonly busy = signal(false);
  protected name = this.auth.user()?.name ?? '';
  protected current = '';
  protected next = '';

  constructor() {
    document.title = 'Minha conta · Docly';
  }

  protected async saveName() {
    this.busy.set(true);
    try {
      const user = await this.api.updateMe(this.name.trim());
      this.auth.setUser(user);
      this.toast.show('Nome atualizado');
    } catch (e) {
      this.toast.error(errorMessage(e));
    } finally {
      this.busy.set(false);
    }
  }

  protected async savePassword() {
    this.busy.set(true);
    try {
      await this.api.changePassword(this.current, this.next);
      this.current = '';
      this.next = '';
      this.toast.show('Senha alterada');
    } catch (e) {
      this.toast.error(errorMessage(e));
    } finally {
      this.busy.set(false);
    }
  }
}
