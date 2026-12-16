"""Checagem de qualidade da documentação: o que está faltando ou quebrado."""

import re

from ..models import Page, Project, Version
from ..schemas import QualityIssue, QualityReport
from ..utils import page_hidden, version_categories

LINK_RE = re.compile(r"\]\((/(?:guides|reference)/[^)#\s?]+)")
WEIGHTS = {"error": 3, "warning": 2, "info": 1}


def _issue(page: Page, severity: str, code: str, message: str) -> QualityIssue:
    return QualityIssue(
        page_id=page.id, page_title=page.title, section=page.section, kind=page.kind,
        method=page.method, severity=severity, code=code, message=message,
    )


def check_quality(project: Project, version: Version) -> QualityReport:
    pages = [p for c in version_categories(project, version.id) for p in c.pages]
    hidden_ids = {p.id for p in pages if page_hidden(p)}  # inclui as páginas de pastas ocultas
    published = {(p.section, p.slug) for p in pages if p.id not in hidden_ids}
    hidden = {(p.section, p.slug) for p in pages if p.id in hidden_ids}
    issues: list[QualityIssue] = []

    for page in pages:
        if page.id in hidden_ids:
            continue
        content = page.content or ""

        for link in LINK_RE.findall(content):
            section, _, slug = link.strip("/").partition("/")
            slug = slug.split("/")[0]
            if (section, slug) in hidden:
                issues.append(_issue(page, "warning", "link_hidden", f"Link para página oculta: {link}"))
            elif (section, slug) not in published:
                issues.append(_issue(page, "error", "broken_link", f"Link quebrado: {link}"))

        if page.kind == "doc":
            if len(content.strip()) < 60:
                issues.append(_issue(page, "warning", "thin_content", "Página quase vazia: escreva pelo menos um parágrafo."))
            continue

        api = page.api or {}
        if not content.strip() and not page.excerpt.strip():
            issues.append(_issue(page, "warning", "no_description", "Endpoint sem descrição."))
        path_params = set(re.findall(r"\{([^}]+)\}", page.path or ""))
        documented = {p["name"] for p in api.get("parameters") or [] if p.get("in") == "path"}
        for name in sorted(path_params - documented):
            issues.append(_issue(page, "error", "undocumented_path_param", f"Parâmetro de path `{name}` não documentado."))
        missing_desc = [p["name"] for p in api.get("parameters") or [] if not (p.get("description") or "").strip()]
        if missing_desc:
            issues.append(_issue(page, "info", "param_no_description", "Parâmetros sem descrição: " + ", ".join(missing_desc[:6])))
        body = api.get("requestBody")
        if body:
            props = (body.get("schema") or {}).get("properties") or {}
            no_desc = [k for k, v in props.items() if not (v or {}).get("description")]
            if no_desc:
                issues.append(_issue(page, "info", "body_no_description", "Campos do corpo sem descrição: " + ", ".join(no_desc[:6])))
            if body.get("example") in (None, "", {}):
                issues.append(_issue(page, "info", "body_no_example", "Corpo sem exemplo."))
        responses = api.get("responses") or []
        if not any(str(r.get("status", "")).startswith("2") for r in responses):
            issues.append(_issue(page, "warning", "no_success_response", "Nenhuma resposta de sucesso (2xx) documentada."))
        elif not any(r.get("example") for r in responses if str(r.get("status", "")).startswith("2")):
            issues.append(_issue(page, "info", "no_response_example", "Resposta de sucesso sem exemplo."))
        if not any(str(r.get("status", ""))[:1] in ("4", "5") for r in responses):
            issues.append(_issue(page, "info", "no_error_response", "Nenhuma resposta de erro documentada."))

    visible = [p for p in pages if p.id not in hidden_ids]
    penalty = sum(WEIGHTS[i.severity] for i in issues)
    budget = max(1, len(visible) * 6)
    score = max(0, min(100, round(100 * (1 - penalty / budget)))) if visible else 100
    order = {"error": 0, "warning": 1, "info": 2}
    issues.sort(key=lambda i: (order[i.severity], i.page_title))
    return QualityReport(
        score=score,
        pages=len(visible),
        errors=sum(1 for i in issues if i.severity == "error"),
        warnings=sum(1 for i in issues if i.severity == "warning"),
        infos=sum(1 for i in issues if i.severity == "info"),
        issues=issues,
    )
