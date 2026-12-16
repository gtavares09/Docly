import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { describe, expect, it, vi } from 'vitest';
import { ApiService } from '../../core/api.service';
import { PublicProjectItem } from '../../core/models';
import { PortalHome } from './portal-home';

function project(slug: string, name: string): PublicProjectItem {
  return { slug, name, description: `Sobre ${name}`, logo_url: '', primary_color: '#2F5BEA' };
}

async function render(list: PublicProjectItem[]) {
  TestBed.configureTestingModule({
    providers: [provideRouter([]), { provide: ApiService, useValue: { publicProjects: async () => list } }],
  });
  const navigate = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
  const fixture = TestBed.createComponent(PortalHome);
  await fixture.whenStable();
  fixture.detectChanges();
  return { el: fixture.nativeElement as HTMLElement, navigate };
}

describe('PortalHome: página inicial para visitantes', () => {
  it('com uma documentação pública, abre direto nela (sem tela de login)', async () => {
    const { navigate } = await render([project('pagamentos', 'Pagamentos API')]);
    expect(navigate).toHaveBeenCalledWith(['/docs', 'pagamentos'], { replaceUrl: true });
  });

  it('com várias, lista todas com link para cada uma', async () => {
    const { el, navigate } = await render([project('a', 'API A'), project('b', 'API B')]);
    expect(navigate).not.toHaveBeenCalled();
    const links = [...el.querySelectorAll<HTMLAnchorElement>('a.portal-card')].map((a) => a.getAttribute('href'));
    expect(links).toEqual(['/docs/a', '/docs/b']);
    expect(el.querySelector('form, input[type=password]')).toBeNull();
  });

  it('mostra a descrição em texto simples (ela pode vir em markdown do OpenAPI ou do Postman)', async () => {
    const md = { ...project('a', 'API A'), description: '# API A — v1\n\nColeção para **testar** a [API REST](https://x.com).\n\n## Início\n\nMais texto.' };
    const { el } = await render([md, project('b', 'API B')]);
    expect(el.querySelector('a.portal-card .muted')!.textContent!.trim()).toBe('Coleção para testar a API REST.');
  });

  it('sem nenhuma publicada, avisa em vez de pedir login', async () => {
    const { el, navigate } = await render([]);
    expect(navigate).not.toHaveBeenCalled();
    expect(el.textContent).toContain('Nenhuma documentação publicada');
    expect(el.querySelector('input[type=password]')).toBeNull();
  });
});
