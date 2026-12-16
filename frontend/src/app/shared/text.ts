/** Primeiro parágrafo de um texto em markdown, sem formatação (descrições podem vir do OpenAPI ou do Postman). */
export function plainSummary(md: string): string {
  const paragraph = (md ?? '')
    .split(/\n\s*\n/)
    .map((p) => p.trim())
    .find((p) => p && !/^(#|---|\*\*\*|\||```|<)/.test(p));
  return (paragraph ?? '')
    .replace(/!\[[^\]]*\]\([^)]*\)/g, ' ')
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
    .replace(/[*_`>#]/g, '')
    .replace(/\s+/g, ' ')
    .trim();
}
