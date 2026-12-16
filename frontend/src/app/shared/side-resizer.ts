import { ChangeDetectionStrategy, Component, DestroyRef, ElementRef, OnInit, inject, input, signal } from '@angular/core';
import { persist, store } from '../core/ui.service';

const STEP = 16;

/**
 * Alça para arrastar a largura da barra lateral (painel e portal).
 *
 * Fica dentro do contêiner em grade da página (que precisa de `position: relative`), na borda
 * direita da barra, e grava a largura na variável CSS `cssVar` desse contêiner; a grade usa a
 * variável na primeira coluna. A largura fica salva no navegador; clique duplo volta ao padrão.
 */
@Component({
  selector: 'app-side-resizer',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: '',
  host: {
    class: 'side-resizer',
    role: 'separator',
    tabindex: '0',
    'aria-orientation': 'vertical',
    'aria-label': 'Largura da barra lateral',
    title: 'Arraste para mudar a largura da barra lateral. Clique duas vezes para voltar ao padrão.',
    '[attr.aria-valuenow]': 'width()',
    '[attr.aria-valuemin]': 'min()',
    '[attr.aria-valuemax]': 'max()',
    '[class.dragging]': 'dragging()',
    '[style.left.px]': 'width()',
    '(pointerdown)': 'start($event)',
    '(dblclick)': 'reset()',
    '(keydown)': 'key($event)',
  },
})
export class SideResizer implements OnInit {
  private host = inject<ElementRef<HTMLElement>>(ElementRef);

  /** Chave no localStorage (uma para o painel, outra para o portal). */
  readonly storageKey = input.required<string>();
  /** Variável CSS que a grade do contêiner usa para a largura da barra. */
  readonly cssVar = input.required<string>();
  /** Largura do CSS, usada até a pessoa arrastar e depois do clique duplo. */
  readonly defaultWidth = input(280);
  readonly min = input(200);
  readonly max = input(560);

  protected readonly width = signal(280);
  protected readonly dragging = signal(false);
  private stopDrag: (() => void) | null = null;

  constructor() {
    inject(DestroyRef).onDestroy(() => this.stopDrag?.());
  }

  ngOnInit() {
    const saved = store<number | null>(this.storageKey(), null);
    if (typeof saved === 'number' && Number.isFinite(saved)) this.apply(saved, false);
    else this.width.set(this.defaultWidth());
  }

  /** Nunca passa da metade da janela, para o conteúdo continuar usável. */
  private limit(): number {
    return Math.max(this.min(), Math.min(this.max(), Math.round(window.innerWidth * 0.5)));
  }

  private apply(w: number, save: boolean) {
    const next = Math.round(Math.min(this.limit(), Math.max(this.min(), w)));
    this.width.set(next);
    this.host.nativeElement.parentElement?.style.setProperty(this.cssVar(), `${next}px`);
    if (save) persist(this.storageKey(), next);
  }

  protected start(ev: PointerEvent) {
    if (ev.button !== 0) return;
    ev.preventDefault();
    const el = this.host.nativeElement;
    const startX = ev.clientX;
    const startW = this.width();
    el.setPointerCapture?.(ev.pointerId);
    this.dragging.set(true);
    document.documentElement.classList.add('resizing-side');
    const move = (e: PointerEvent) => this.apply(startW + e.clientX - startX, false);
    const end = () => {
      el.removeEventListener('pointermove', move);
      el.removeEventListener('pointerup', end);
      el.removeEventListener('pointercancel', end);
      document.documentElement.classList.remove('resizing-side');
      this.dragging.set(false);
      this.stopDrag = null;
      persist(this.storageKey(), this.width());
    };
    el.addEventListener('pointermove', move);
    el.addEventListener('pointerup', end);
    el.addEventListener('pointercancel', end);
    this.stopDrag = end;
  }

  protected key(ev: KeyboardEvent) {
    const delta = ev.key === 'ArrowLeft' ? -STEP : ev.key === 'ArrowRight' ? STEP : 0;
    if (!delta) return;
    ev.preventDefault();
    this.apply(this.width() + delta, true);
  }

  protected reset() {
    try {
      localStorage.removeItem(this.storageKey());
    } catch {
      /* armazenamento indisponível */
    }
    this.host.nativeElement.parentElement?.style.removeProperty(this.cssVar());
    this.width.set(this.defaultWidth());
  }
}
