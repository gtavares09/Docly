import { ChangeDetectionStrategy, Component, inject, input, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { ApiService } from '../../core/api.service';
import { PublicPage } from '../../core/models';
import { Icon } from '../../shared/icon';
import { TimeAgoPipe } from '../../shared/pipes';
import { DocsStore } from './docs-store';

@Component({
  selector: 'app-page-footer',
  imports: [FormsModule, RouterLink, Icon, TimeAgoPipe],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <footer class="page-footer">
      <div class="feedback">
        @switch (state()) {
          @case ('ask') {
            <span>Esta página ajudou?</span>
            <button class="btn btn-sm" (click)="vote(true)"><app-icon name="thumbs-up" [size]="14" /> Sim</button>
            <button class="btn btn-sm" (click)="vote(false)"><app-icon name="thumbs-down" [size]="14" /> Não</button>
          }
          @case ('comment') {
            <form class="feedback-form" (ngSubmit)="sendComment()">
              <label for="fb">O que faltou? Seu comentário vai direto para o time que mantém esta documentação.</label>
              <textarea id="fb" class="textarea" name="comment" [(ngModel)]="comment" rows="3" placeholder="Ex.: faltou um exemplo de resposta de erro"></textarea>
              <div class="row">
                <button class="btn btn-sm btn-primary" type="submit">Enviar comentário</button>
                <button class="btn btn-sm btn-ghost" type="button" (click)="state.set('done')">Pular</button>
              </div>
            </form>
          }
          @case ('done') {
            <span class="thanks"><app-icon name="check" [size]="14" /> Obrigado pelo retorno.</span>
          }
        }
        <span class="spacer"></span>
        <span class="faint updated">Atualizado {{ page().updated_at | timeAgo }}</span>
      </div>

      @if (page().prev || page().next) {
        <nav class="pager" aria-label="Navegação entre páginas">
          @if (page().prev; as prev) {
            <a class="pager-link" [routerLink]="[store.linkBase(), prev.section, prev.slug]">
              <span class="faint"><app-icon name="arrow-left" [size]="14" /> Anterior</span>
              <span class="pager-title">{{ prev.title }}</span>
            </a>
          } @else {
            <span></span>
          }
          @if (page().next; as next) {
            <a class="pager-link next" [routerLink]="[store.linkBase(), next.section, next.slug]">
              <span class="faint">Próxima <app-icon name="arrow-right" [size]="14" /></span>
              <span class="pager-title">{{ next.title }}</span>
            </a>
          }
        </nav>
      }
    </footer>
  `,
})
export class PageFooter {
  private api = inject(ApiService);
  protected store = inject(DocsStore);
  readonly page = input.required<PublicPage>();
  protected readonly state = signal<'ask' | 'comment' | 'done'>('ask');
  protected comment = '';

  protected async vote(helpful: boolean) {
    if (helpful) {
      this.state.set('done');
      this.api.feedback(this.store.slug(), this.page().id, true).catch(() => undefined);
    } else {
      this.state.set('comment');
    }
  }

  protected sendComment() {
    this.api.feedback(this.store.slug(), this.page().id, false, this.comment).catch(() => undefined);
    this.state.set('done');
  }
}
