import { TreeCategory, TreePage } from '../core/models';

/**
 * Árvore de pastas montada a partir da lista que a API manda: em ordem de leitura (cada pasta seguida
 * das suas subpastas), com parent_id e depth. Pastas importadas do Postman mantêm as subpastas assim.
 */
export interface CategoryTree {
  roots: TreeCategory[];
  children(cat: TreeCategory): TreeCategory[];
  /** Páginas da pasta e de todas as subpastas, com as subpáginas, em ordem de leitura. */
  pages(cat: TreeCategory): TreePage[];
  /** Pastas acima dela, da mais próxima até a raiz. */
  ancestors(cat: TreeCategory): TreeCategory[];
  /** Caminho da raiz até ela: "01 · Conta / Usuários". */
  path(cat: TreeCategory): string;
  /** Pasta onde a página está (direto nela, não numa subpasta). */
  owner(pageSlug: string): TreeCategory | null;
  /** Pasta oculta que esconde esta: ela mesma ou a mais próxima acima dela (null = publicada). */
  hiddenBy(cat: TreeCategory): TreeCategory | null;
}

function flatten(pages: TreePage[]): TreePage[] {
  return pages.flatMap((p) => [p, ...flatten(p.children)]);
}

export function categoryTree(cats: TreeCategory[]): CategoryTree {
  const byId = new Map(cats.map((c) => [c.id, c]));
  const kids = new Map<number, TreeCategory[]>();
  const roots: TreeCategory[] = [];
  for (const c of cats) {
    const parent = c.parent_id != null && c.parent_id !== c.id ? byId.get(c.parent_id) : undefined;
    if (parent) {
      const list = kids.get(parent.id) ?? [];
      list.push(c);
      kids.set(parent.id, list);
    } else {
      roots.push(c);
    }
  }

  const children = (cat: TreeCategory) => kids.get(cat.id) ?? [];
  const pagesMemo = new Map<number, TreePage[]>();
  const pages = (cat: TreeCategory, seen = new Set<number>()): TreePage[] => {
    const cached = pagesMemo.get(cat.id);
    if (cached) return cached;
    seen.add(cat.id);
    const all = [...flatten(cat.pages), ...children(cat).filter((c) => !seen.has(c.id)).flatMap((c) => pages(c, seen))];
    pagesMemo.set(cat.id, all);
    return all;
  };
  const ancestors = (cat: TreeCategory) => {
    const out: TreeCategory[] = [];
    let cur = cat.parent_id != null ? byId.get(cat.parent_id) : undefined;
    while (cur && cur !== cat && !out.includes(cur)) {
      out.push(cur);
      cur = cur.parent_id != null ? byId.get(cur.parent_id) : undefined;
    }
    return out;
  };
  const ownerBySlug = new Map<string, TreeCategory>();
  for (const c of cats) for (const p of flatten(c.pages)) if (!ownerBySlug.has(p.slug)) ownerBySlug.set(p.slug, c);

  return {
    roots,
    children,
    pages: (cat) => pages(cat),
    ancestors,
    path: (cat) => [...ancestors(cat).reverse(), cat].map((c) => c.title).join(' / '),
    owner: (slug) => ownerBySlug.get(slug) ?? null,
    hiddenBy: (cat) => (cat.hidden ? cat : (ancestors(cat).find((c) => c.hidden) ?? null)),
  };
}
