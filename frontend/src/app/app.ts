import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { RouterOutlet } from '@angular/router';
import { AuthService } from './core/auth.service';
import { ToastService } from './core/ui.service';
import { Icon } from './shared/icon';

@Component({
  selector: 'app-root',
  imports: [RouterOutlet, Icon],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <router-outlet />
    <div class="toasts" aria-live="polite">
      @for (t of toast.toasts(); track t.id) {
        <div class="toast" [class.error]="t.kind === 'error'" role="status">
          <app-icon [name]="t.kind === 'error' ? 'alert' : 'check'" />
          <span>{{ t.text }}</span>
        </div>
      }
    </div>
  `,
})
export class App {
  protected toast = inject(ToastService);

  constructor() {
    inject(AuthService).refresh();
  }
}
