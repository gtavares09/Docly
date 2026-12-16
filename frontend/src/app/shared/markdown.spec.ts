import { describe, expect, it } from 'vitest';
import { renderMarkdown } from './markdown';

describe('renderMarkdown', () => {
  it('renderiza callouts no estilo GitHub e ReadMe', () => {
    const { html } = renderMarkdown('> [!WARNING] Cuidado\n> Texto do alerta.\n\n> 📘 Nota do ReadMe\n> Corpo.');
    expect(html).toContain('callout warning');
    expect(html).toContain('<p class="callout-title">Cuidado</p>');
    expect(html).toContain('callout note');
  });

  it('agrupa blocos de código seguidos em abas', () => {
    const { html } = renderMarkdown('```bash cURL\ncurl x\n```\n```python Python\nprint(1)\n```');
    expect(html.match(/class="code-tab/g)?.length).toBe(2);
    expect(html).toContain('>cURL<');
  });

  it('gera sumário com ids únicos para h2/h3', () => {
    const { toc, html } = renderMarkdown('## Erros\n### Erros\n## Ação rápida');
    expect(toc.map((t) => t.id)).toEqual(['erros', 'erros-1', 'acao-rapida']);
    expect(html).toContain('id="acao-rapida"');
  });

  it('renderiza :::steps com títulos numerados e código dentro', () => {
    const { html } = renderMarkdown(':::steps\n### Gere o token\nTexto\n```bash\necho ":::"\n```\n### Chame a API\nOutro\n:::');
    expect(html.match(/class="md-step"/g)?.length).toBe(2);
    expect(html).toContain('md-step-title">Gere o token');
    expect(html).toContain('echo');
  });

  it('renderiza :::tabs, :::cards e :::accordion', () => {
    const src = ':::tabs\n@tab Node\nA\n@tab Python\nB\n:::\n\n:::cards\n- [Início](/guides/inicio) Comece aqui\n:::\n\n:::accordion Pergunta?\nResposta\n:::';
    const { html } = renderMarkdown(src);
    expect(html.match(/data-mdtab=/g)?.length).toBe(2);
    expect(html).toContain('class="md-card" href="/guides/inicio"');
    expect(html).toContain('<summary>Pergunta?</summary>');
  });

  it('remove scripts e handlers maliciosos', () => {
    const { html } = renderMarkdown('<img src=x onerror="alert(1)"><script>alert(2)</script>[x](javascript:alert(3))');
    expect(html).not.toContain('onerror');
    expect(html).not.toContain('<script');
    expect(html).not.toContain('javascript:');
  });
});
