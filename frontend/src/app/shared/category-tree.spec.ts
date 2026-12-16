import { describe, expect, it } from 'vitest';
import { TreeCategory, TreePage } from '../core/models';
import { categoryTree } from './category-tree';
import { plainSummary } from './text';

function page(id: number, slug: string, children: TreePage[] = []): TreePage {
  return { id, category_id: 0, parent_id: null, section: 'reference', kind: 'endpoint', title: slug, slug, hidden: false, order: 0, method: 'get', path: '/', children };
}

function cat(id: number, title: string, parent_id: number | null, depth: number, pages: TreePage[] = []): TreeCategory {
  return { id, title, slug: `c${id}`, section: 'reference', order: id, parent_id, depth, hidden: false, pages };
}

// Como a API manda: em ordem de leitura, cada pasta seguida das suas subpastas.
const CATS = [
  cat(1, '00 · Comece aqui', null, 0, [page(10, 'me')]),
  cat(2, '01 · Conta', null, 0),
  cat(3, 'Usuários', 2, 1, [page(11, 'listar-usuarios', [page(12, 'filtros')])]),
  cat(4, 'Configurações', 2, 1),
  cat(5, 'Quadro', 4, 2, [page(13, 'ver-quadro')]),
];

describe('categoryTree: pastas dentro de pastas', () => {
  const tree = categoryTree(CATS);

  it('separa as pastas da raiz e as subpastas de cada uma', () => {
    expect(tree.roots.map((c) => c.title)).toEqual(['00 · Comece aqui', '01 · Conta']);
    expect(tree.children(CATS[1]).map((c) => c.title)).toEqual(['Usuários', 'Configurações']);
    expect(tree.children(CATS[3]).map((c) => c.title)).toEqual(['Quadro']);
    expect(tree.children(CATS[4])).toEqual([]);
  });

  it('junta as páginas da pasta e das subpastas (com as subpáginas)', () => {
    expect(tree.pages(CATS[1]).map((p) => p.slug)).toEqual(['listar-usuarios', 'filtros', 'ver-quadro']);
    expect(tree.pages(CATS[0]).map((p) => p.slug)).toEqual(['me']);
  });

  it('sabe as pastas acima e o caminho de cada uma', () => {
    expect(tree.ancestors(CATS[4]).map((c) => c.title)).toEqual(['Configurações', '01 · Conta']);
    expect(tree.path(CATS[4])).toBe('01 · Conta / Configurações / Quadro');
    expect(tree.path(CATS[0])).toBe('00 · Comece aqui');
  });

  it('acha a pasta onde a página está (inclusive subpágina)', () => {
    expect(tree.owner('filtros')?.title).toBe('Usuários');
    expect(tree.owner('ver-quadro')?.title).toBe('Quadro');
    expect(tree.owner('nao-existe')).toBeNull();
  });

  it('sabe qual pasta oculta esconde a pasta (ela mesma ou uma acima)', () => {
    const cats = CATS.map((c) => ({ ...c, hidden: c.id === 4 }));
    const t = categoryTree(cats);
    expect(t.hiddenBy(cats[4])?.title).toBe('Configurações'); // Quadro, dentro de Configurações
    expect(t.hiddenBy(cats[3])?.title).toBe('Configurações');
    expect(t.hiddenBy(cats[2])).toBeNull(); // Usuários, irmã de Configurações
    expect(t.hiddenBy(cats[1])).toBeNull();
  });

  it('pasta com pai que não veio na lista fica na raiz', () => {
    const orphan = categoryTree([cat(7, 'Solta', 99, 1)]);
    expect(orphan.roots.map((c) => c.title)).toEqual(['Solta']);
  });
});

describe('plainSummary: descrição em texto simples', () => {
  it('pega o primeiro parágrafo de texto, sem markdown', () => {
    const md = '# CRM — API v1\n\nColeção para **testar** a [API REST](https://x.com).\n\n---\n\n## Início\n\nMais texto.';
    expect(plainSummary(md)).toBe('Coleção para testar a API REST.');
  });

  it('texto simples fica como está', () => {
    expect(plainSummary('Gestão de pedidos')).toBe('Gestão de pedidos');
    expect(plainSummary('')).toBe('');
  });
});
