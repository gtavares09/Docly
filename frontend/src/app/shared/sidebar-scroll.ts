/** Posição vertical na tela (como a de getBoundingClientRect). */
interface Box {
  top: number;
  height: number;
}

/**
 * Para onde rolar uma lista (a barra lateral) para que o item fique no centro dela.
 * Devolve null quando o item já está à vista, com folga de `margin` px nas bordas: assim, clicar num
 * item visível não faz a lista pular; só quem chega de fora (busca, link) é levado até ele.
 */
export function centerScrollTop(container: Box & { scrollTop: number }, item: Box, margin = 48): number | null {
  const offset = item.top - container.top;
  const visible = offset >= margin && offset + item.height <= container.height - margin;
  if (visible) return null;
  const target = Math.max(0, Math.round(container.scrollTop + offset - (container.height - item.height) / 2));
  return Math.abs(target - container.scrollTop) < 1 ? null : target;
}
