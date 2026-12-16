import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { RouterLink, RouterLinkActive } from '@angular/router';
import { AuthService } from '../core/auth.service';
import { ThemeService } from '../core/ui.service';
import { Brand } from './brand';
import { Icon } from './icon';

/** Barra superior das telas da conta (projetos, minha conta). */
@Component({
  selector: 'app-topbar',
  imports: [RouterLink, RouterLinkActive, Brand, Icon],
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { class: 'app-topbar', '(document:click)': 'menu.set(false)' },
  template: `
    <div class="topbar-inner">
      <a routerLink="/dashboard" class="topbar-brand" aria-label="Docly, início"><app-brand [size]="28" /></a>
      <nav class="topbar-nav">
        <a routerLink="/dashboard" routerLinkActive="active" [routerLinkActiveOptions]="{ exact: true }">Projetos</a>
        <a routerLink="/account" routerLinkActive="active">Minha conta</a>
      </nav>
      <span class="spacer"></span>
      <button class="btn btn-ghost btn-icon" (click)="theme.toggle()" [attr.aria-label]="theme.theme() === 'dark' ? 'Usar tema claro' : 'Usar tema escuro'">
        <app-icon [name]="theme.theme() === 'dark' ? 'sun' : 'moon'" />
      </button>
      <div class="menu-wrap">
        <button class="user-chip" (click)="menu.set(!menu()); $event.stopPropagation()" [attr.aria-expanded]="menu()" aria-label="Menu da conta">
          <span class="avatar-circle">{{ (auth.user()?.name || '?').charAt(0) }}</span>
          <span class="user-chip-name">{{ auth.user()?.name }}</span>
          <app-icon name="chevron-down" [size]="13" />
        </button>
        @if (menu()) {
          <div class="menu right" (click)="$event.stopPropagation()">
            <div class="menu-user">
              <strong>{{ auth.user()?.name }}</strong>
              <span class="faint">{{ auth.user()?.email }}</span>
            </div>
            <a routerLink="/account" (click)="menu.set(false)"><app-icon name="user" [size]="14" /> Minha conta</a>
            <button (click)="auth.logout()"><app-icon name="logout" [size]="14" /> Sair</button>
          </div>
        }
      </div>
    </div>
    <div class="spectrum"><i></i><i></i><i></i><i></i><i></i></div>
  `,
})
export class AppTopbar {
  protected auth = inject(AuthService);
  protected theme = inject(ThemeService);
  protected readonly menu = signal(false);
}
