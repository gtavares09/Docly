import { NgTemplateOutlet } from '@angular/common';
import { ChangeDetectionStrategy, Component, inject, input, signal } from '@angular/core';
import { ToastService, copyText } from '../core/ui.service';
import { Icon } from './icon';
import { JsonPath, jsonPathText, n8nExpression } from './request-tools';

const PAGE = 50;

/**
 * Resposta JSON navegável. Clicar num campo copia a expressão do n8n para ele
 * (ex.: {{ $json.results[0].title }}), pronta para colar no próximo nó.
 */
@Component({
  selector: 'app-json-tree',
  imports: [NgTemplateOutlet, Icon],
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { class: 'json-tree' },
  template: `
    <ng-container *ngTemplateOutlet="node; context: { $implicit: value(), path: [], key: null, last: true }" />

    <ng-template #node let-v let-path="path" let-key="key" let-last="last">
      @let complex = isComplex(v);
      @let id = pathId(path);
      @let open = complex && isOpen(id, path.length);
      <div class="jt-row" [style.padding-left.px]="path.length * 14">
        @if (complex) {
          <button class="jt-toggle" (click)="toggle(id, path.length)" [attr.aria-label]="open ? 'Recolher' : 'Expandir'" [attr.aria-expanded]="open">
            <app-icon [name]="open ? 'chevron-down' : 'chevron-right'" [size]="12" />
          </button>
        } @else {
          <span class="jt-spacer"></span>
        }
        @if (key !== null) {
          <button class="jt-key" (click)="pick(path)" [title]="'Copiar ' + expr(path)">{{ keyLabel(key) }}</button><span class="jt-punct">: </span>
        }
        @if (complex) {
          @if (open) {
            <span class="jt-punct">{{ isArray(v) ? '[' : '{' }}</span>
          } @else {
            <button class="jt-summary" (click)="toggle(id, path.length)">{{ summary(v) }}</button><span class="jt-punct">{{ last ? '' : ',' }}</span>
          }
        } @else {
          <button class="jt-val {{ kind(v) }}" (click)="pick(path)" [title]="'Copiar ' + expr(path)">{{ format(v) }}</button><span class="jt-punct">{{ last ? '' : ',' }}</span>
        }
      </div>
      @if (open) {
        @let list = entries(v, id);
        @for (entry of list.items; track entry[0]; let l = $last) {
          <ng-container *ngTemplateOutlet="node; context: { $implicit: entry[1], path: child(path, entry[0], v), key: entry[0], last: l && !list.hidden }" />
        }
        @if (list.hidden) {
          <div class="jt-row" [style.padding-left.px]="(path.length + 1) * 14">
            <span class="jt-spacer"></span>
            <button class="jt-more" (click)="more(id)">mostrar mais {{ list.hidden }}</button>
          </div>
        }
        <div class="jt-row" [style.padding-left.px]="path.length * 14">
          <span class="jt-spacer"></span><span class="jt-punct">{{ isArray(v) ? ']' : '}' }}{{ last ? '' : ',' }}</span>
        </div>
      }
    </ng-template>
  `,
})
export class JsonTree {
  private toast = inject(ToastService);
  readonly value = input.required<unknown>();
  /** Profundidade que já abre expandida. */
  readonly depth = input(2);

  private readonly toggled = signal<Record<string, boolean>>({});
  private readonly limits = signal<Record<string, number>>({});

  protected isComplex(v: unknown): v is object {
    return v !== null && typeof v === 'object';
  }

  protected isArray(v: unknown): boolean {
    return Array.isArray(v);
  }

  protected pathId(path: JsonPath): string {
    return JSON.stringify(path);
  }

  protected isOpen(id: string, level: number): boolean {
    return this.toggled()[id] ?? level < this.depth();
  }

  protected toggle(id: string, level: number) {
    const now = this.isOpen(id, level);
    this.toggled.update((t) => ({ ...t, [id]: !now }));
  }

  protected more(id: string) {
    this.limits.update((l) => ({ ...l, [id]: (l[id] ?? PAGE) + PAGE * 4 }));
  }

  protected entries(v: object, id: string): { items: [string | number, unknown][]; hidden: number } {
    const all: [string | number, unknown][] = Array.isArray(v) ? v.map((x, i) => [i, x]) : Object.entries(v);
    const limit = this.limits()[id] ?? PAGE;
    return { items: all.slice(0, limit), hidden: Math.max(0, all.length - limit) };
  }

  protected child(path: JsonPath, key: string | number, parent: unknown): JsonPath {
    return [...path, Array.isArray(parent) ? Number(key) : String(key)];
  }

  protected keyLabel(key: string | number): string {
    return typeof key === 'number' ? String(key) : JSON.stringify(key);
  }

  protected summary(v: object): string {
    if (Array.isArray(v)) return v.length ? `[ ${v.length} ${v.length === 1 ? 'item' : 'itens'} ]` : '[]';
    const keys = Object.keys(v);
    if (!keys.length) return '{}';
    const head = keys.slice(0, 3).join(', ');
    return `{ ${head}${keys.length > 3 ? ', …' : ''} }`;
  }

  protected kind(v: unknown): string {
    if (v === null) return 'null';
    return typeof v === 'string' ? 'str' : typeof v === 'number' ? 'num' : typeof v === 'boolean' ? 'bool' : '';
  }

  protected format(v: unknown): string {
    if (typeof v === 'string') return JSON.stringify(v.length > 400 ? v.slice(0, 400) + '…' : v);
    return String(v);
  }

  protected expr(path: JsonPath): string {
    return n8nExpression(path);
  }

  protected async pick(path: JsonPath) {
    const expr = n8nExpression(path);
    if (await copyText(expr)) this.toast.show(`Copiado ${expr} (caminho ${jsonPathText(path) || 'raiz'}). Cole num campo do n8n.`);
  }
}
