"""Importação (OpenAPI 3.x / Swagger 2.0, JSON ou YAML) e exportação (OpenAPI 3.1) de especificações."""

from __future__ import annotations

import copy
import fnmatch
import json
import re
from collections import Counter
from typing import Any

import yaml
from sqlalchemy.orm import Session

from ..models import Category, Page, Project, Version
from ..schemas import DiffChange, SpecDiff, normalize_api
from ..utils import (
    INTRO_PLACEHOLDER,
    build_tree,
    category_paths,
    page_hidden,
    plain_summary,
    reader_titles,
    slugify,
    unique_page_slug,
    unique_slug,
    version_categories,
)
from .postman import is_postman_collection, is_postman_environment, postman_to_openapi, unwrap

METHODS = ["get", "post", "put", "patch", "delete", "head", "options"]


class SpecError(ValueError):
    pass


# ------------------------------------------------------------------ parsing
def parse_spec(raw: str | bytes) -> dict[str, Any]:
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="replace")
    raw = raw.strip()
    if not raw:
        raise SpecError("O arquivo está vazio.")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        try:
            data = yaml.safe_load(raw)
        except yaml.YAMLError as exc:
            raise SpecError(f"Não foi possível ler o arquivo como JSON nem YAML: {exc}") from exc
    data = unwrap(data)
    if is_postman_collection(data):
        data = postman_to_openapi(data)
    elif is_postman_environment(data):
        raise SpecError("Este arquivo é um ambiente do Postman (variáveis), não uma coleção. Exporte a coleção: no Postman, clique nos três pontos da coleção > Export.")
    if not isinstance(data, dict) or not ("openapi" in data or "swagger" in data):
        raise SpecError("O arquivo não parece ser OpenAPI, Swagger nem uma coleção do Postman (faltam os campos 'openapi', 'swagger' ou 'info'/'item').")
    if not isinstance(data.get("paths"), dict):
        raise SpecError("A especificação não possui 'paths'.")
    return data


def _pointer(root: dict[str, Any], ref: str) -> Any:
    if not ref.startswith("#/"):
        return None
    node: Any = root
    for part in ref[2:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if isinstance(node, dict) and part in node:
            node = node[part]
        else:
            return None
    return node


def resolve(node: Any, root: dict[str, Any], stack: tuple[str, ...] = (), depth: int = 0) -> Any:
    """Resolve recursivamente $ref locais, protegendo contra ciclos."""
    if depth > 40:
        return {}
    if isinstance(node, dict):
        if "$ref" in node and isinstance(node["$ref"], str):
            ref = node["$ref"]
            name = ref.split("/")[-1]
            if ref in stack:
                return {"type": "object", "description": f"Referência circular para {name}"}
            target = _pointer(root, ref)
            if target is None:
                return {"type": "object", "description": f"Referência não encontrada: {ref}"}
            resolved = resolve(copy.deepcopy(target), root, stack + (ref,), depth + 1)
            if isinstance(resolved, dict):
                siblings = {k: v for k, v in node.items() if k != "$ref"}
                if siblings:
                    resolved = {**resolved, **resolve(siblings, root, stack, depth + 1)}
                if "properties" in resolved:
                    resolved.setdefault("title", name)
            return resolved
        return {k: resolve(v, root, stack, depth + 1) for k, v in node.items()}
    if isinstance(node, list):
        return [resolve(v, root, stack, depth + 1) for v in node]
    return node


def merge_all_of(schema: Any) -> Any:
    if isinstance(schema, list):
        return [merge_all_of(s) for s in schema]
    if not isinstance(schema, dict):
        return schema
    schema = {k: merge_all_of(v) for k, v in schema.items()}
    if "allOf" in schema and isinstance(schema["allOf"], list):
        merged: dict[str, Any] = {"type": "object", "properties": {}, "required": []}
        for part in schema["allOf"]:
            if not isinstance(part, dict):
                continue
            merged["properties"].update(part.get("properties", {}))
            merged["required"] += part.get("required", [])
            for key in ("description", "example", "title"):
                if key in part and key not in merged:
                    merged[key] = part[key]
        rest = {k: v for k, v in schema.items() if k != "allOf"}
        merged.update({k: v for k, v in rest.items() if k not in ("properties", "required")})
        merged["properties"].update(rest.get("properties", {}))
        merged["required"] += rest.get("required", [])
        if not merged["required"]:
            merged.pop("required")
        return merged
    return schema


# ------------------------------------------------------------------ exemplos
def sample_from_schema(schema: Any, depth: int = 0) -> Any:
    if not isinstance(schema, dict) or depth > 8:
        return None
    if "example" in schema:
        return schema["example"]
    if isinstance(schema.get("examples"), list) and schema["examples"]:
        return schema["examples"][0]
    if "default" in schema:
        return schema["default"]
    if isinstance(schema.get("enum"), list) and schema["enum"]:
        return schema["enum"][0]
    for key in ("oneOf", "anyOf"):
        if isinstance(schema.get(key), list) and schema[key]:
            return sample_from_schema(schema[key][0], depth + 1)
    typ = schema.get("type")
    if isinstance(typ, list):
        typ = next((t for t in typ if t != "null"), "string")
    if typ == "object" or "properties" in schema:
        return {k: sample_from_schema(v, depth + 1) for k, v in (schema.get("properties") or {}).items()}
    if typ == "array":
        item = sample_from_schema(schema.get("items") or {}, depth + 1)
        return [item] if item is not None else []
    if typ == "integer":
        return 0
    if typ == "number":
        return 0.0
    if typ == "boolean":
        return True
    fmt = schema.get("format", "")
    return {
        "date-time": "2026-01-01T12:00:00Z",
        "date": "2026-01-01",
        "email": "usuario@exemplo.com",
        "uuid": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
        "uri": "https://exemplo.com",
        "url": "https://exemplo.com",
    }.get(fmt, "string")


def _pretty(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        try:
            return json.dumps(json.loads(value), indent=2, ensure_ascii=False)
        except (json.JSONDecodeError, TypeError):
            return value
    return json.dumps(value, indent=2, ensure_ascii=False)


def _pick_media(content: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    if not isinstance(content, dict) or not content:
        return "application/json", {}
    for ct in ("application/json", "application/x-www-form-urlencoded", "multipart/form-data"):
        if ct in content:
            return ct, content[ct] or {}
    ct = next(iter(content))
    return ct, content[ct] or {}


def _media_example(media: dict[str, Any]) -> Any:
    if "example" in media:
        return media["example"]
    examples = media.get("examples")
    if isinstance(examples, dict) and examples:
        first = next(iter(examples.values()))
        if isinstance(first, dict) and "value" in first:
            return first["value"]
    return sample_from_schema(media.get("schema") or {})


# ------------------------------------------------------------------ Swagger 2.0 -> formato interno
def _swagger2_servers(spec: dict[str, Any]) -> list[str]:
    host = spec.get("host")
    if not host:
        return []
    scheme = (spec.get("schemes") or ["https"])[0]
    return [f"{scheme}://{host}{spec.get('basePath', '')}"]


def _convert_operation_v2(op: dict[str, Any], path_params: list[dict[str, Any]], spec: dict[str, Any]) -> dict[str, Any]:
    params, body = [], None
    form_props: dict[str, Any] = {}
    form_required: list[str] = []
    for p in path_params + (op.get("parameters") or []):
        if not isinstance(p, dict):
            continue
        if p.get("in") == "body":
            schema = p.get("schema") or {}
            body = {
                "contentType": "application/json",
                "required": bool(p.get("required")),
                "description": p.get("description", ""),
                "schema": schema,
                "example": sample_from_schema(schema),
            }
        elif p.get("in") == "formData":
            form_props[p["name"]] = {k: v for k, v in p.items() if k not in ("name", "in", "required")}
            if p.get("required"):
                form_required.append(p["name"])
        else:
            schema = {k: p[k] for k in ("type", "format", "enum", "default", "items", "example") if k in p}
            params.append({**p, "schema": schema or {"type": "string"}})
    if form_props and not body:
        body = {
            "contentType": "application/x-www-form-urlencoded",
            "schema": {"type": "object", "properties": form_props, "required": form_required},
        }
    responses = []
    for status, r in (op.get("responses") or {}).items():
        r = r or {}
        example = None
        if isinstance(r.get("examples"), dict) and r["examples"]:
            example = next(iter(r["examples"].values()))
        elif r.get("schema"):
            example = sample_from_schema(r["schema"])
        responses.append({"status": str(status), "description": r.get("description", ""), "example": _pretty(example), "schema": r.get("schema")})
    return {"parameters": params, "requestBody": body, "responses": responses}


# ------------------------------------------------------------------ OpenAPI 3 -> formato interno
def _convert_operation_v3(op: dict[str, Any], path_params: list[dict[str, Any]]) -> dict[str, Any]:
    merged: dict[tuple[str, str], dict[str, Any]] = {}
    for p in path_params + (op.get("parameters") or []):
        if isinstance(p, dict) and "name" in p:
            merged[(p["name"], p.get("in", "query"))] = p
    params = []
    for p in merged.values():
        schema = dict(p.get("schema") or {"type": "string"})
        if "example" in p and "example" not in schema:
            schema["example"] = p["example"]
        params.append({
            "name": p["name"],
            "in": p.get("in", "query") if p.get("in") in ("path", "query", "header", "cookie") else "query",
            "required": bool(p.get("required")) or p.get("in") == "path",
            "description": p.get("description", ""),
            "schema": schema,
        })

    body = None
    rb = op.get("requestBody")
    if isinstance(rb, dict):
        ct, media = _pick_media(rb.get("content") or {})
        body = {
            "contentType": ct,
            "required": bool(rb.get("required")),
            "description": rb.get("description", ""),
            "schema": media.get("schema") or {"type": "object", "properties": {}},
            "example": _media_example(media),
        }

    responses = []
    for status, r in (op.get("responses") or {}).items():
        r = r if isinstance(r, dict) else {}
        ct, media = _pick_media(r.get("content") or {})
        responses.append({
            "status": str(status),
            "description": r.get("description", ""),
            "contentType": ct,
            "example": _pretty(_media_example(media)) if media else "",
            "schema": media.get("schema"),
        })
    return {"parameters": params, "requestBody": body, "responses": responses}


def _auth_from_spec(spec: dict[str, Any]) -> dict[str, str] | None:
    schemes = (spec.get("components") or {}).get("securitySchemes") or spec.get("securityDefinitions") or {}
    for scheme in schemes.values():
        if not isinstance(scheme, dict):
            continue
        typ = scheme.get("type")
        if typ == "apiKey":
            return {"auth_type": "apiKey", "auth_name": scheme.get("name", "Authorization"), "auth_in": scheme.get("in", "header") if scheme.get("in") in ("header", "query") else "header"}
        if typ == "http" and scheme.get("scheme", "").lower() == "bearer":
            return {"auth_type": "bearer", "auth_name": "Authorization", "auth_in": "header"}
        if typ in ("http", "basic") and (typ == "basic" or scheme.get("scheme", "").lower() == "basic"):
            return {"auth_type": "basic", "auth_name": "Authorization", "auth_in": "header"}
        if typ in ("oauth2", "openIdConnect"):
            return {"auth_type": "bearer", "auth_name": "Authorization", "auth_in": "header"}
    return None


def _x_code_samples(op: dict[str, Any]) -> list[dict[str, str]]:
    """Lê exemplos de código escritos à mão (extensões x-codeSamples / x-code-samples)."""
    samples = op.get("x-codeSamples") or op.get("x-code-samples") or []
    aliases = {"curl": "shell", "bash": "shell", "sh": "shell", "javascript": "node", "js": "node", "c#": "csharp", "cs": "csharp"}
    out = []
    for s in samples if isinstance(samples, list) else []:
        if isinstance(s, dict) and s.get("source"):
            lang = str(s.get("lang", "shell")).lower()
            out.append({"lang": aliases.get(lang, lang), "label": str(s.get("label") or s.get("lang") or ""), "code": str(s["source"])})
    return out


# ------------------------------------------------------------------ nomes legíveis
_VERSION_SEG = re.compile(r"^(v\d+(\.\d+)?|api)$", re.I)
VERBS = {"post": "Criar", "put": "Atualizar", "patch": "Atualizar", "delete": "Excluir"}
# Tags com mais endpoints que isto são divididas pelo recurso do caminho (ex.: tag "crm" -> Deals, Persons…)
SPLIT_TAG_OVER = 30


def humanize_segment(seg: str) -> str:
    text = re.sub(r"[-_]+", " ", seg).strip()
    return text[:1].upper() + text[1:] if text else seg


def _singular(word: str) -> str:
    lower = word.lower()
    if lower.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if lower.endswith(("sses", "uses", "xes")):
        return word[:-2]
    if lower.endswith("s") and not lower.endswith("ss") and len(word) > 3:
        return word[:-1]
    return word


def human_title(method: str, path: str) -> str:
    """Título para operações sem summary: GET /v1/crm/deals/{id}/ -> "Ver deal"; POST .../{id}/notes/ -> "Criar notes de deal"."""
    segs = [x for x in path.strip("/").split("/") if x and not _VERSION_SEG.match(x)]
    if not segs or all(x.startswith("{") for x in segs):
        return f"{method.upper()} {path}"
    ends_with_param = segs[-1].startswith("{")
    lits = [(i, x) for i, x in enumerate(segs) if not x.startswith("{")]
    idx, last = lits[-1]
    resource = humanize_segment(last).lower()
    parent = ""
    # sub-recurso: o segmento anterior é um parâmetro (/deals/{id}/notes)
    if idx > 0 and segs[idx - 1].startswith("{") and len(lits) > 1:
        parent = _singular(humanize_segment(lits[-2][1]).lower())
    if ends_with_param:
        resource = _singular(resource)
    if method == "get":
        verb = "Ver" if ends_with_param else "Listar"
    elif method == "post" and parent and not last.lower().endswith("s"):
        # POST /deals/{id}/mark-won/ parece uma ação, não uma criação
        return f"{humanize_segment(last)} ({parent})"
    else:
        verb = VERBS.get(method, method.upper())
    return f"{verb} {resource}" + (f" de {parent}" if parent else "")


def _subgroup(path: str, tag: str) -> str | None:
    lits = [x for x in path.strip("/").split("/") if x and not x.startswith("{")]
    i = 0
    while i < len(lits) and (_VERSION_SEG.match(lits[i]) or lits[i].lower() == tag.lower()):
        i += 1
    return lits[i] if i < len(lits) else None


def split_large_tags(ops: list[dict[str, Any]], limit: int = SPLIT_TAG_OVER) -> None:
    """Uma tag enorme (comum no drf-spectacular, que usa o 1º segmento do caminho) vira uma categoria por recurso."""
    for tag, count in Counter(o["tag"] for o in ops).items():
        if count <= limit:
            continue
        group = [o for o in ops if o["tag"] == tag]
        subs = [_subgroup(o["path"], tag) for o in group]
        if len({x for x in subs if x}) < 2:
            continue
        for o, sub in zip(group, subs, strict=True):
            if sub:
                o["tag"] = humanize_segment(sub)


def spec_source(spec: dict[str, Any]) -> str:
    if spec.get("x-docly-source") == "postman":
        return "postman"
    return "swagger" if str(spec.get("swagger", "")).startswith("2") else "openapi"


def parse_operations(spec: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]], list[str]]:
    """Converte a especificação em uma lista de operações no formato interno."""
    warnings: list[str] = [str(w) for w in spec.get("x-docly-warnings") or []]
    is_v2 = str(spec.get("swagger", "")).startswith("2")
    resolved = merge_all_of(resolve(spec, spec))
    ops: list[dict[str, Any]] = []
    for path, item in (resolved.get("paths") or {}).items():
        if not isinstance(item, dict):
            continue
        path_params = [p for p in item.get("parameters") or [] if isinstance(p, dict)]
        for method in METHODS:
            op = item.get(method)
            if not isinstance(op, dict):
                continue
            api = _convert_operation_v2(op, path_params, resolved) if is_v2 else _convert_operation_v3(op, path_params)
            api["deprecated"] = bool(op.get("deprecated"))
            api["codeSamples"] = _x_code_samples(op)
            try:
                api = normalize_api(api)
            except Exception as exc:  # noqa: BLE001 - não interrompe a importação por causa de um endpoint
                warnings.append(f"{method.upper()} {path}: estrutura ignorada ({exc})")
                api = normalize_api({})
            description = op.get("description") or ""
            if op.get("summary") and description == op.get("summary"):
                description = ""
            tags = [str(t) for t in op.get("tags") or []]
            ops.append({
                "method": method,
                "path": path,
                "tag": tags[0] if tags else "Endpoints",
                "tags": tags,
                # x-internal: convenção (Redocly e outros) para rotas que não vão para a documentação pública
                "internal": bool(op.get("x-internal") or item.get("x-internal")),
                "title": str(op.get("summary") or human_title(method, path))[:300],
                # Sem summary, o título é gerado: quem renomeou no painel não perde o nome na próxima sincronização.
                "auto_title": not op.get("summary"),
                "operation_id": op.get("operationId"),
                "description": description,
                "api": api,
            })
    if not ops:
        warnings.append("Nenhuma operação encontrada em 'paths'.")
    return resolved, ops, warnings


# ------------------------------------------------------------------ regras de exclusão
def _norm_path(path: str) -> str:
    return "/" + path.strip().strip("/") if path.strip("/") else "/"


def _path_matches(path: str, pattern: str) -> bool:
    """Com curinga (* ? [), compara como glob, e o * atravessa "/". Sem curinga, casa o caminho e tudo abaixo dele."""
    path, pattern = _norm_path(path), pattern.strip()
    if any(c in pattern for c in "*?["):
        return fnmatch.fnmatchcase(path, pattern) or fnmatch.fnmatchcase(path + "/", pattern) or fnmatch.fnmatchcase(path, pattern.rstrip("/"))
    pattern = _norm_path(pattern)
    return path == pattern or path.startswith(pattern.rstrip("/") + "/")


def compile_exclusions(patterns: list[str] | None) -> list[tuple[str, str | None, str]]:
    """Linhas aceitas: "/v1/admin" (caminho e tudo abaixo), "/v1/*/interno", "POST /v1/token", "tag:Interno"."""
    rules: list[tuple[str, str | None, str]] = []
    for raw in patterns or []:
        line = str(raw).strip()
        if not line or line.startswith("#"):
            continue
        if line.lower().startswith("tag:"):
            rules.append(("tag", None, line[4:].strip().lower()))
            continue
        method = None
        parts = line.split(None, 1)
        if len(parts) == 2 and parts[0].lower() in METHODS:
            method, line = parts[0].lower(), parts[1].strip()
        rules.append(("path", method, line))
    return rules


def is_excluded(method: str, path: str, tags: list[str], rules: list[tuple[str, str | None, str]]) -> bool:
    lowered = {t.lower() for t in tags}
    for kind, rule_method, pattern in rules:
        if kind == "tag":
            if pattern in lowered:
                return True
        elif (rule_method is None or rule_method == method) and _path_matches(path, pattern):
            return True
    return False


def _page_tags(page: Page) -> list[str]:
    """Para as regras "tag:": o nome da pasta, o das pastas acima dela e o caminho todo ("Pai / Filho")."""
    titles: list[str] = []
    cat, seen = page.category, set()
    while cat is not None and cat.id not in seen:
        seen.add(cat.id)
        titles.append(cat.title)
        cat = cat.parent
    return titles + ([" / ".join(reversed(titles))] if len(titles) > 1 else [])


def _tag_paths(spec: dict[str, Any]) -> dict[str, tuple[str, ...]]:
    """Tags com x-docly-path (coleções do Postman e exportações do Docly) viram subpastas: ["Pai", "Filho"]."""
    out: dict[str, tuple[str, ...]] = {}
    for t in spec.get("tags") or []:
        path = t.get("x-docly-path") if isinstance(t, dict) else None
        if t and t.get("name") and isinstance(path, list) and path and all(isinstance(x, str) and x.strip() for x in path):
            out[str(t["name"])] = tuple(x.strip()[:200] for x in path)
    return out


def _without_title(md: str) -> str:
    """Tira o título (# ...) do começo: a página onde o texto entra já tem o dela."""
    return re.sub(r"^\s*#[ \t]+[^\n]*\n+", "", md, count=1).strip() + "\n"


def apply_overview(project: Project, version: Version, overview: str) -> None:
    """Texto de apresentação da especificação (info.description; no Postman, a visão geral da coleção).

    - A descrição curta do projeto (cards e cabeçalhos) recebe só o primeiro parágrafo, em texto simples.
    - O texto inteiro, em markdown, vai para a página "Introdução" enquanto ela tiver o texto padrão.
    Nada que já foi escrito no painel é sobrescrito.
    """
    # Importações antigas copiavam o texto inteiro (cortado em 2000 caracteres) para a descrição.
    if not project.description or project.description == overview[:2000]:
        project.description = plain_summary(overview)
    for cat in version_categories(project, version.id, "guides"):
        for page in cat.pages:
            if page.slug == "introducao" and INTRO_PLACEHOLDER in (page.content or ""):
                page.content = _without_title(overview)
                return


def _reading_order(categories: list[Category]) -> list[Category]:
    """Pastas em ordem de leitura: cada uma seguida das suas subpastas."""
    by_id = {c.id: c for c in categories}
    return [by_id[t.id] for t in build_tree(categories, include_hidden=True)]


# ------------------------------------------------------------------ diff (mudanças incompatíveis)
def _params_by_key(api: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    return {(p["name"], p["in"]): p for p in api.get("parameters") or []}


def _body_required(api: dict[str, Any]) -> set[str]:
    body = api.get("requestBody") or {}
    return set((body.get("schema") or {}).get("required") or [])


def _body_props(api: dict[str, Any]) -> set[str]:
    body = api.get("requestBody") or {}
    return set(((body.get("schema") or {}).get("properties") or {}).keys())


def diff_endpoint(old: dict[str, Any], new: dict[str, Any]) -> tuple[list[str], bool]:
    details: list[str] = []
    breaking = False
    op, np_ = _params_by_key(old), _params_by_key(new)
    for key, p in np_.items():
        if key not in op:
            if p.get("required"):
                details.append(f"Novo parâmetro obrigatório `{key[0]}` ({key[1]})")
                breaking = True
            else:
                details.append(f"Novo parâmetro opcional `{key[0]}` ({key[1]})")
        elif p.get("required") and not op[key].get("required"):
            details.append(f"Parâmetro `{key[0]}` passou a ser obrigatório")
            breaking = True
        elif (p.get("schema") or {}).get("type") != (op[key].get("schema") or {}).get("type"):
            details.append(f"Tipo do parâmetro `{key[0]}` mudou de {(op[key].get('schema') or {}).get('type')} para {(p.get('schema') or {}).get('type')}")
            breaking = True
    for key in op:
        if key not in np_:
            details.append(f"Parâmetro `{key[0]}` ({key[1]}) removido")
            breaking = True

    if new.get("requestBody") and not old.get("requestBody"):
        details.append("Passou a aceitar corpo na requisição")
        breaking = breaking or bool(new["requestBody"].get("required"))
    elif old.get("requestBody") and not new.get("requestBody"):
        details.append("Não aceita mais corpo na requisição")
        breaking = True
    elif old.get("requestBody") and new.get("requestBody"):
        added_req = _body_required(new) - _body_required(old)
        if added_req:
            details.append("Novos campos obrigatórios no corpo: " + ", ".join(f"`{f}`" for f in sorted(added_req)))
            breaking = True
        removed = _body_props(old) - _body_props(new)
        if removed:
            details.append("Campos removidos do corpo: " + ", ".join(f"`{f}`" for f in sorted(removed)))
            breaking = True
        added = _body_props(new) - _body_props(old) - added_req
        if added:
            details.append("Novos campos opcionais no corpo: " + ", ".join(f"`{f}`" for f in sorted(added)))

    old_status = {r["status"] for r in old.get("responses") or []}
    new_status = {r["status"] for r in new.get("responses") or []}
    for st in sorted(new_status - old_status):
        details.append(f"Nova resposta documentada: {st}")
    for st in sorted(old_status - new_status):
        details.append(f"Resposta {st} removida")
        breaking = breaking or st.startswith("2")
    if new.get("deprecated") and not old.get("deprecated"):
        details.append("Marcado como descontinuado")
    return details, breaking


def compute_diff(existing: list[Page], ops: list[dict[str, Any]]) -> SpecDiff:
    diff = SpecDiff()
    old = {(p.method, p.path): p for p in existing if p.kind == "endpoint"}
    new = {(o["method"], o["path"]): o for o in ops}
    for key, o in new.items():
        if key not in old:
            diff.added.append(DiffChange(method=o["method"], path=o["path"], title=o["title"]))
        else:
            details, breaking = diff_endpoint(old[key].api or {}, o["api"])
            if details:
                diff.changed.append(DiffChange(method=o["method"], path=o["path"], title=o["title"], breaking=breaking, details=details))
    for key, p in old.items():
        if key not in new and not page_hidden(p):  # endpoint de pasta oculta não vai para o changelog
            diff.removed.append(DiffChange(method=p.method, path=p.path, title=p.title, breaking=True, details=["Endpoint removido da especificação"]))
    return diff


def diff_markdown(diff: SpecDiff) -> str:
    def line(c: DiffChange) -> str:
        return f"- `{c.method.upper()} {c.path}` — {c.title}"

    parts: list[str] = []
    breaking = [c for c in diff.removed + diff.changed if c.breaking]
    if breaking:
        parts.append("> [!WARNING] Mudanças incompatíveis\n> Revise sua integração: as alterações abaixo podem quebrar chamadas existentes.\n")
        for c in breaking:
            parts.append(line(c))
            parts.extend(f"  - {d}" for d in c.details)
        parts.append("")
    if diff.added:
        parts.append("## Novos endpoints\n")
        parts.extend(line(c) for c in diff.added)
        parts.append("")
    others = [c for c in diff.changed if not c.breaking]
    if others:
        parts.append("## Melhorias\n")
        for c in others:
            parts.append(line(c))
            parts.extend(f"  - {d}" for d in c.details)
        parts.append("")
    return "\n".join(parts).strip()


# ------------------------------------------------------------------ importação
def import_spec(
    db: Session,
    project: Project,
    spec: dict[str, Any],
    version: Version,
    mode: str = "sync",
    exclude: list[str] | None = None,
    new_hidden: bool | None = None,
) -> dict[str, Any]:
    """Importa a especificação na versão informada.

    mode:
      - sync: atualiza endpoints existentes (mesmo método + caminho), cria os novos e oculta os removidos.
              Textos escritos no painel são preservados quando a especificação não traz descrição.
      - merge: só adiciona (pode duplicar endpoints).
      - replace: apaga toda a referência da versão e importa do zero.

    exclude: padrões de rotas que nunca entram (padrão: os do projeto). Operações com x-internal também ficam de fora.
    new_hidden: endpoints novos entram ocultos, para revisão (padrão: a configuração do projeto).

    Visibilidade: a sincronização só volta a mostrar um endpoint que ela mesma ocultou. Um endpoint
    ocultado à mão no painel continua oculto, mesmo que siga na especificação.
    """
    rules = compile_exclusions(project.import_exclude if exclude is None else exclude)
    hide_new = project.import_new_hidden if new_hidden is None else new_hidden
    resolved, all_ops, warnings = parse_operations(spec)
    tag_paths = _tag_paths(resolved)
    for o in all_ops:
        # "tag:Notas" também exclui o que está na subpasta Notas
        o["tags"] = [*o["tags"], *tag_paths.get(o["tag"], ())]
    ops, excluded_ops = [], []
    for o in all_ops:
        (excluded_ops if o["internal"] or is_excluded(o["method"], o["path"], o["tags"], rules) else ops).append(o)
    if all_ops and not ops:
        warnings.append("Todos os endpoints caíram nas regras de exclusão. Revise as regras.")
    if spec_source(spec) != "postman":
        # As pastas do Postman foram montadas por alguém; só as tags enormes do OpenAPI são divididas.
        split_large_tags(ops)

    existing_pages = [p for c in version_categories(project, version.id, "reference") for p in c.pages]

    def page_excluded(page: Page) -> bool:
        return page.kind == "endpoint" and is_excluded(page.method, page.path, _page_tags(page), rules)

    # Endpoints já publicados que agora caem numa regra: ficam ocultos e não aparecem como "removidos" no diff
    # (o changelog é público depois de revisado, e não deve citar rotas internas).
    excluded_keys = {(o["method"], o["path"]) for o in excluded_ops}
    excluded: list[DiffChange] = [DiffChange(method=o["method"], path=o["path"], title=o["title"]) for o in excluded_ops]
    for page in existing_pages:
        if page.kind == "endpoint" and not page.hidden and (page.method, page.path) not in excluded_keys and page_excluded(page):
            excluded.append(DiffChange(method=page.method, path=page.path, title=page.title))
    diff_pages = [p for p in existing_pages if (p.method, p.path) not in excluded_keys and not page_excluded(p)]
    diff = compute_diff(diff_pages, ops) if mode == "sync" else None

    if mode == "replace":
        for cat in version_categories(project, version.id, "reference"):
            db.delete(cat)
        db.flush()
        db.expire(project, ["categories", "pages"])
        db.expire(version, ["categories"])
        existing_pages = []

    hidden_now = 0
    for page in existing_pages:
        if not page.hidden and ((page.method, page.path) in excluded_keys or page_excluded(page)):
            page.hidden = True
            page.hidden_by_sync = True
            hidden_now += 1

    info = resolved.get("info") or {}
    overview = str(info.get("description") or "")
    if overview.strip():
        apply_overview(project, version, overview)

    is_v2 = str(spec.get("swagger", "")).startswith("2")
    servers = _swagger2_servers(resolved) if is_v2 else [s.get("url", "") for s in resolved.get("servers") or [] if isinstance(s, dict)]
    servers = [s.rstrip("/") for s in servers if s and s.startswith(("http://", "https://"))]
    if servers and (mode == "replace" or not project.base_url):
        project.base_url = servers[0]
    if len(servers) > 1 and not project.servers:
        project.servers = [{"name": _server_name(s, i), "url": s} for i, s in enumerate(servers[1:6], start=2) if s != project.base_url]

    auth = _auth_from_spec(resolved)
    if auth and (mode == "replace" or project.auth_type == "none"):
        project.auth_type, project.auth_name, project.auth_in = auth["auth_type"], auth["auth_name"], auth["auth_in"]

    ref_cats = version_categories(project, version.id, "reference")
    paths = category_paths(ref_cats)
    existing_cats: dict[tuple[str, ...], Category] = {}
    for c in sorted(ref_cats, key=lambda c: (c.order, c.id)):
        existing_cats.setdefault(paths[c.id], c)
    next_cat_order = max([c.order for c in ref_cats] or [-1]) + 1
    created_categories = 0
    page_counters: dict[int, int] = {}

    def folders_of(tag: str) -> tuple[str, ...]:
        return tag_paths.get(tag) or (tag,)

    def category_for(path: tuple[str, ...]) -> Category:
        """A pasta desse caminho, criando ela (e as pastas acima) se ainda não existir."""
        nonlocal next_cat_order, created_categories
        if path in existing_cats:
            return existing_cats[path]
        parent = category_for(path[:-1]) if len(path) > 1 else None
        used = {c.slug for c in version_categories(project, version.id, "reference")}
        cat = Category(
            project=project, version=version, section="reference", title=path[-1], parent_id=parent.id if parent else None,
            slug=unique_slug(slugify(path[-1], "endpoints"), lambda s: s in used), order=next_cat_order,
        )
        next_cat_order += 1
        created_categories += 1
        existing_cats[path] = cat
        db.add(cat)
        db.flush()
        return cat

    used_tags = {o["tag"] for o in ops}
    for t in resolved.get("tags") or []:
        # Só cria categorias que vão receber endpoints (uma tag só de rotas excluídas não deve aparecer).
        if isinstance(t, dict) and t.get("name") in used_tags:
            category_for(folders_of(t["name"]))

    by_key = {(p.method, p.path): p for p in existing_pages if p.kind == "endpoint"} if mode == "sync" else {}
    created = updated = 0
    hidden = hidden_now
    new_pages: list[Page] = []
    seen: set[tuple[str, str]] = set()
    for o in ops:
        key = (o["method"], o["path"])
        seen.add(key)
        page = by_key.get(key)
        if page:
            page.api = o["api"]
            if not o.get("auto_title") or not page.title:
                page.title = o["title"]
            if o["description"]:
                page.content = o["description"]
            if page.hidden and page.hidden_by_sync:
                page.hidden = False
                page.hidden_by_sync = False
            updated += 1
            continue
        cat = category_for(folders_of(o["tag"]))
        order = page_counters.get(cat.id, len(cat.pages))
        page_counters[cat.id] = order + 1
        page = Page(
            project=project, version_id=version.id, category=cat, section="reference", kind="endpoint",
            title=o["title"], slug=unique_page_slug(db, version.id, "reference", o["operation_id"] or o["title"]),
            content=o["description"], method=o["method"], path=o["path"], api=o["api"], order=order,
            hidden=hide_new, hidden_by_sync=False,
        )
        db.add(page)
        db.flush()
        new_pages.append(page)
        created += 1

    if mode == "sync":
        for key, page in by_key.items():
            if key not in seen and not page.hidden:
                page.hidden = True
                page.hidden_by_sync = True
                hidden += 1

    return {
        "categories": created_categories, "endpoints": created, "updated": updated, "hidden": hidden,
        "title": info.get("title", ""), "warnings": warnings, "diff": diff, "source": spec_source(spec),
        "excluded": excluded, "new_hidden": len(new_pages) if hide_new else 0,
        "new_hidden_ids": [p.id for p in new_pages] if hide_new else [],
    }


def _server_name(url: str, index: int) -> str:
    host = url.split("://", 1)[-1].split("/", 1)[0]
    for word, label in (("sandbox", "Sandbox"), ("staging", "Staging"), ("homolog", "Homologação"), ("hml", "Homologação"), ("dev", "Desenvolvimento"), ("localhost", "Local"), ("127.0.0.1", "Local")):
        if word in host:
            return label
    return host or f"Servidor {index}"


def spec_yaml(spec: dict[str, Any]) -> str:
    return yaml.safe_dump(spec, allow_unicode=True, sort_keys=False, width=120)


def export_spec(project: Project, version: Version, include_hidden: bool = False) -> dict[str, Any]:
    paths: dict[str, dict[str, Any]] = {}
    tags = []
    cats = version_categories(project, version.id, "reference")
    # Para o leitor, os títulos com a numeração refeita sem as ocultas (como na barra lateral).
    cat_titles, page_titles = ({}, {}) if include_hidden else reader_titles(cats)
    folder_paths = category_paths(cats, cat_titles)
    for cat in _reading_order(cats):
        # Subpasta: a tag tem o caminho todo ("Pai / Filho") e x-docly-path, para a importação refazer a árvore.
        folder = folder_paths[cat.id]
        tag = " / ".join(folder)
        tags.append({"name": tag, **({"x-docly-path": list(folder)} if len(folder) > 1 else {})})
        for page in sorted(cat.pages, key=lambda p: p.order):
            if page.kind != "endpoint" or (page_hidden(page) and not include_hidden):
                continue
            api = page.api or {}
            op: dict[str, Any] = {
                "operationId": page.slug,
                "summary": page_titles.get(page.id, page.title),
                "tags": [tag],
            }
            if page.content:
                op["description"] = page.content
            if api.get("deprecated"):
                op["deprecated"] = True
            if api.get("codeSamples"):
                op["x-codeSamples"] = [{"lang": c["lang"], "label": c.get("label") or c["lang"], "source": c["code"]} for c in api["codeSamples"]]
            if api.get("parameters"):
                op["parameters"] = [
                    {k: v for k, v in {"name": p["name"], "in": p["in"], "required": p.get("required", False), "description": p.get("description") or None, "schema": p.get("schema")}.items() if v is not None}
                    for p in api["parameters"]
                ]
            body = api.get("requestBody")
            if body:
                media: dict[str, Any] = {"schema": body.get("schema") or {}}
                if body.get("example") is not None:
                    media["example"] = body["example"]
                op["requestBody"] = {"required": body.get("required", False), "content": {body.get("contentType", "application/json"): media}}
                if body.get("description"):
                    op["requestBody"]["description"] = body["description"]
            responses: dict[str, Any] = {}
            for r in api.get("responses") or []:
                entry: dict[str, Any] = {"description": r.get("description") or "Resposta"}
                if r.get("example") or r.get("schema"):
                    media = {}
                    if r.get("schema"):
                        media["schema"] = r["schema"]
                    if r.get("example"):
                        try:
                            media["example"] = json.loads(r["example"])
                        except (json.JSONDecodeError, TypeError):
                            media["example"] = r["example"]
                    entry["content"] = {r.get("contentType") or "application/json": media}
                responses[str(r.get("status", "200"))] = entry
            op["responses"] = responses or {"200": {"description": "OK"}}
            paths.setdefault(page.path or "/", {})[page.method] = op

    spec: dict[str, Any] = {
        "openapi": "3.1.0",
        "info": {"title": project.name, "version": version.name, "description": project.description},
        "servers": [{"url": project.base_url}] if project.base_url else [],
        "tags": tags,
        "paths": paths,
    }
    scheme = None
    if project.auth_type == "apiKey":
        scheme = {"type": "apiKey", "name": project.auth_name, "in": project.auth_in}
    elif project.auth_type == "bearer":
        scheme = {"type": "http", "scheme": "bearer"}
    elif project.auth_type == "basic":
        scheme = {"type": "http", "scheme": "basic"}
    if scheme:
        spec["components"] = {"securitySchemes": {"auth": scheme}}
        spec["security"] = [{"auth": []}]
    return spec



# ------------------------------------------------------------------ Postman
def export_postman(project: Project, version: Version, include_hidden: bool = False) -> dict[str, Any]:
    """Coleção Postman v2.1 com uma pasta por categoria (subpastas dentro) e a URL base como variável."""
    roots: list[dict[str, Any]] = []
    nodes: dict[int, dict[str, Any]] = {}
    cats = version_categories(project, version.id, "reference")
    cat_titles, page_titles = ({}, {}) if include_hidden else reader_titles(cats)
    for cat in _reading_order(cats):
        items: list[dict[str, Any]] = []
        for page in sorted(cat.pages, key=lambda p: p.order):
            if page.kind != "endpoint" or (page_hidden(page) and not include_hidden):
                continue
            api = page.api or {}
            params = api.get("parameters") or []
            path = page.path or "/"
            for prm in params:
                if prm["in"] == "path":
                    path = path.replace("{" + prm["name"] + "}", ":" + prm["name"])
            request: dict[str, Any] = {
                "method": page.method.upper(),
                "description": page.content or "",
                "header": [{"key": prm["name"], "value": "", "description": prm.get("description", "")} for prm in params if prm["in"] == "header"],
                "url": {
                    "raw": "{{baseUrl}}" + path,
                    "host": ["{{baseUrl}}"],
                    "path": [seg for seg in path.strip("/").split("/") if seg],
                    "query": [{"key": prm["name"], "value": "", "description": prm.get("description", ""), "disabled": not prm.get("required")} for prm in params if prm["in"] == "query"],
                    "variable": [{"key": prm["name"], "value": str((prm.get("schema") or {}).get("example", "")), "description": prm.get("description", "")} for prm in params if prm["in"] == "path"],
                },
            }
            body = api.get("requestBody")
            if body:
                example = body.get("example")
                if example is None:
                    example = sample_from_schema(body.get("schema") or {})
                request["header"].append({"key": "Content-Type", "value": body.get("contentType", "application/json")})
                request["body"] = {"mode": "raw", "raw": example if isinstance(example, str) else json.dumps(example, indent=2, ensure_ascii=False)}
            responses = [
                {"name": f"{r.get('status')} {r.get('description') or ''}".strip(), "code": int(r["status"]) if str(r.get("status", "")).isdigit() else 200,
                 "header": [{"key": "Content-Type", "value": r.get("contentType") or "application/json"}], "body": r.get("example") or "", "originalRequest": request}
                for r in api.get("responses") or [] if r.get("example")
            ]
            items.append({"name": page_titles.get(page.id, page.title), "request": request, "response": responses})
        node = {"name": cat_titles.get(cat.id, cat.title), "item": items}
        nodes[cat.id] = node
        # A pasta pai vem antes na ordem de leitura; as subpastas entram depois das requisições dela.
        (nodes[cat.parent_id]["item"] if cat.parent_id in nodes else roots).append(node)

    def has_requests(folder: dict[str, Any]) -> bool:
        folder["item"] = [i for i in folder["item"] if "request" in i or has_requests(i)]
        return bool(folder["item"])

    folders = [f for f in roots if has_requests(f)]

    collection: dict[str, Any] = {
        "info": {"name": f"{project.name} ({version.name})", "description": project.description, "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"},
        "variable": [{"key": "baseUrl", "value": project.base_url}],
        "item": folders,
    }
    if project.auth_type == "apiKey":
        collection["auth"] = {"type": "apikey", "apikey": [{"key": "key", "value": project.auth_name}, {"key": "value", "value": "{{apiKey}}"}, {"key": "in", "value": project.auth_in}]}
        collection["variable"].append({"key": "apiKey", "value": ""})
    elif project.auth_type == "bearer":
        collection["auth"] = {"type": "bearer", "bearer": [{"key": "token", "value": "{{token}}"}]}
        collection["variable"].append({"key": "token", "value": ""})
    elif project.auth_type == "basic":
        collection["auth"] = {"type": "basic", "basic": [{"key": "username", "value": "{{username}}"}, {"key": "password", "value": "{{password}}"}]}
    return collection
