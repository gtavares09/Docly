import { ChangeDetectionStrategy, Component, input } from '@angular/core';

/**
 * Marca do Docly: cinco linhas nas cores dos métodos HTTP (GET, POST, PUT, PATCH, DELETE),
 * como uma lista de endpoints vista de longe.
 */
@Component({
  selector: 'app-brand',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <svg class="brand-mark" [attr.width]="size()" [attr.height]="size()" viewBox="0 0 32 32" aria-hidden="true">
      <rect width="32" height="32" rx="9" fill="var(--brand-tile, #12152e)" />
      <rect x="7" y="7.5" width="12" height="2.6" rx="1.3" fill="#2fd19c" />
      <rect x="7" y="11.6" width="17" height="2.6" rx="1.3" fill="#5c8bff" />
      <rect x="10" y="15.7" width="11" height="2.6" rx="1.3" fill="#f4ad3d" />
      <rect x="10" y="19.8" width="15" height="2.6" rx="1.3" fill="#a685ff" />
      <rect x="7" y="23.9" width="8" height="2.6" rx="1.3" fill="#ff6b70" />
    </svg>
    @if (label()) {
      <span class="brand-word">Docly</span>
    }
  `,
  host: {
    style:
      'display:inline-flex;align-items:center;gap:10px;font-weight:750;font-size:18px;letter-spacing:-0.035em;color:var(--brand-text, var(--text))',
  },
})
export class Brand {
  readonly size = input(28);
  readonly label = input(true);
}
