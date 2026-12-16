import { describe, expect, it } from 'vitest';
import { centerScrollTop } from './sidebar-scroll';

// Barra lateral de 400px que começa 100px abaixo do topo da janela; itens de 30px.
const box = (scrollTop: number) => ({ top: 100, height: 400, scrollTop });
const item = (top: number) => ({ top, height: 30 });

describe('centerScrollTop', () => {
  it('não mexe quando o item já está à vista', () => {
    expect(centerScrollTop(box(0), item(300))).toBeNull();
  });

  it('centraliza um item que está abaixo da parte visível', () => {
    // 800px abaixo do topo da lista; para centralizar sobram (400 - 30) / 2 = 185px acima dele
    expect(centerScrollTop(box(0), item(900))).toBe(615);
  });

  it('centraliza um item que ficou acima da parte visível', () => {
    expect(centerScrollTop(box(1000), item(40))).toBe(755);
  });

  it('centraliza um item colado na borda, mesmo que um pedaço apareça', () => {
    expect(centerScrollTop(box(0), item(480))).toBe(195);
  });

  it('não rola para antes do começo da lista', () => {
    expect(centerScrollTop(box(20), item(90))).toBe(0);
  });

  it('não mexe quando o item já está no centro, mesmo numa barra baixa', () => {
    const short = { top: 100, height: 80, scrollTop: 500 };
    expect(centerScrollTop(short, { top: 125, height: 30 })).toBeNull();
  });
});
