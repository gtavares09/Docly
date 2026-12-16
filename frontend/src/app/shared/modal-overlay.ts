import { Directive, ElementRef, afterNextRender, inject, output } from '@angular/core';

/**
 * Fundo escuro de um modal: fecha ao clicar fora da caixa e foca o campo marcado com `autofocus`
 * (o navegador ignora `autofocus` em conteúdo inserido depois que a página carregou).
 *
 * Não troque por `(mousedown)="$event.target === $event.currentTarget && fechar()"`: quando o
 * clique é dentro do modal essa expressão vale `false`, e o Angular cancela o evento sempre que o
 * handler devolve `false`. Um mousedown cancelado impede os campos de receber foco.
 */
@Directive({
  selector: '[appOverlay]',
  host: { class: 'overlay', '(mousedown)': 'onMouseDown($event)' },
})
export class ModalOverlay {
  readonly dismiss = output<void>();
  private readonly el: HTMLElement = inject(ElementRef).nativeElement;

  constructor() {
    afterNextRender(() => this.el.querySelector<HTMLElement>('[autofocus]')?.focus());
  }

  protected onMouseDown(ev: MouseEvent): void {
    if (ev.target === ev.currentTarget) this.dismiss.emit();
  }
}
