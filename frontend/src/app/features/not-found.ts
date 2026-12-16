import { ChangeDetectionStrategy, Component } from '@angular/core';
import { RouterLink } from '@angular/router';

@Component({
  selector: 'app-not-found',
  imports: [RouterLink],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <main style="min-height:100vh;display:grid;place-items:center;padding:24px">
      <div class="empty" style="max-width:420px">
        <span class="method get lg">404</span>
        <h3>Página não encontrada</h3>
        <p>O endereço pode ter mudado ou a página foi removida.</p>
        <a class="btn btn-primary" routerLink="/">Ir para o início</a>
      </div>
    </main>
  `,
})
export class NotFound {}
