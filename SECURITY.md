# Segurança

## Como reportar uma vulnerabilidade

Não abra uma issue pública para falhas de segurança.

Use o reporte privado do GitHub: na aba **Security** deste repositório, clique em **Report a vulnerability**. Só os mantenedores veem o relato.

Inclua, se possível:

- o que a falha permite fazer e qual parte do Docly é afetada (backend, frontend, Try It, MCP, sincronização…);
- os passos para reproduzir;
- a versão ou o commit testado.

Respondemos o quanto antes e avisamos quando a correção for publicada.

## Boas práticas para quem hospeda o Docly

- Defina `DOCLY_SECRET_KEY` com 32 ou mais caracteres aleatórios e nunca a versione.
- Mantenha `DOCLY_ENV=production`: ele liga o bloqueio de redes privadas no Try It (proteção contra SSRF), desliga o Swagger e a conta de demonstração.
- Coloque o Docly atrás de HTTPS.
- Veja o checklist completo em [README.md](README.md#checklist-antes-de-abrir-para-o-público).
