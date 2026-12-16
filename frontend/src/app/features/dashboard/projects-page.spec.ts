import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { beforeEach, describe, expect, it } from 'vitest';
import { ApiService } from '../../core/api.service';
import { ProjectsPage } from './projects-page';

function mousedown(el: Element) {
  const ev = new MouseEvent('mousedown', { bubbles: true, cancelable: true });
  el.dispatchEvent(ev);
  return ev;
}

describe('ProjectsPage: modal de novo projeto', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideRouter([]), { provide: ApiService, useValue: { projects: async () => [] } }],
    });
  });

  async function openModal() {
    const fixture = TestBed.createComponent(ProjectsPage);
    await fixture.whenStable();
    const el: HTMLElement = fixture.nativeElement;
    el.querySelector<HTMLButtonElement>('.dash-hero .btn-primary')!.click();
    await fixture.whenStable();
    return { fixture, el };
  }

  it('deixa os campos receberem foco (o clique dentro do modal não é cancelado)', async () => {
    const { el } = await openModal();
    for (const id of ['np-name', 'np-slug']) {
      expect(mousedown(el.querySelector(`#${id}`)!).defaultPrevented).toBe(false);
    }
    expect(el.querySelector('.modal')).not.toBeNull();
  });

  it('foca o nome ao abrir e preenche o endereço a partir dele', async () => {
    const { fixture, el } = await openModal();
    const name = el.querySelector<HTMLInputElement>('#np-name')!;
    expect(document.activeElement).toBe(name);

    name.value = 'Pagamentos API';
    name.dispatchEvent(new Event('input'));
    await fixture.whenStable();
    expect(el.querySelector<HTMLInputElement>('#np-slug')!.value).toBe('pagamentos-api');
  });

  it('fecha ao clicar no fundo escuro', async () => {
    const { fixture, el } = await openModal();
    mousedown(el.querySelector('.overlay')!);
    await fixture.whenStable();
    expect(el.querySelector('.modal')).toBeNull();
  });
});
