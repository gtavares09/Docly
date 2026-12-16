"""Conversão de coleções do Postman (v2.0 e v2.1) para OpenAPI 3.

A coleção vira uma especificação comum e segue pelo mesmo caminho da importação de OpenAPI,
então sincronização, detecção de mudanças e changelog funcionam igual.

- Cada pasta vira uma categoria, e as subpastas ficam dentro dela: a tag se chama "Pai / Filho"
  e leva o caminho em `x-docly-path` (["Pai", "Filho"]), que a importação usa para montar a árvore.
- O texto de apresentação da coleção vira a página "Introdução" (veja openapi.import_spec).
- `{{baseUrl}}` e outras variáveis no começo da URL viram o servidor da API.
- `:id` e `{{id}}` no caminho viram parâmetros de path.
- Exemplos salvos no Postman viram as respostas documentadas, com o schema deduzido do exemplo.
  Sem exemplo salvo, a resposta escrita na descrição ("**Resposta** `200`" + bloco JSON) faz esse papel,
  para aparecer junto dos campos na aba "Testar" do portal.
- Requisições com o mesmo método e caminho (ex.: a mesma listagem com filtros diferentes) são unidas.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from typing import Any

METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}
SKIP_HEADERS = {"content-type", "authorization", "accept", "user-agent", "content-length", "host", "cookie"}
_VAR = re.compile(r"\{\{\s*([^}]+?)\s*\}\}")
_DATE_TIME = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
# Linha "Resposta ..." / "Response ..." / "Retorno ..." (pode ser título, item de lista ou negrito)
# seguida, depois de linhas em branco, de um bloco de código cercado (``` ou ~~~).
_TEXT_RESPONSE = re.compile(
    r"^[ \t]*(?:#{1,6}[ \t]*|[-*+][ \t]+)?(?:\*\*|__)?[ \t]*(?:exemplo de |example )?(?:resposta|response|retorno)\b(?P<rest>[^\n]*)\n"
    r"(?:[ \t]*\n)*"
    r"[ \t]*(?P<fence>`{3,}|~{3,})[ \t]*(?P<lang>[\w+-]*)[^\n]*\n"
    r"(?P<code>.*?)^[ \t]*(?P=fence)[ \t]*$",
    re.IGNORECASE | re.MULTILINE | re.DOTALL,
)


def is_postman_collection(data: Any) -> bool:
    if not isinstance(data, dict):
        return False
    info = data.get("info")
    if not isinstance(info, dict) or not isinstance(data.get("item"), list):
        return False
    return "getpostman.com" in str(info.get("schema", "")) or "_postman_id" in info


def is_postman_environment(data: Any) -> bool:
    return isinstance(data, dict) and isinstance(data.get("values"), list) and (
        data.get("_postman_variable_scope") == "environment" or "_postman_exported_using" in data
    )


def unwrap(data: Any) -> Any:
    """A API do Postman devolve {"collection": {...}}; o export do app devolve a coleção direto."""
    if isinstance(data, dict) and isinstance(data.get("collection"), dict) and is_postman_collection(data["collection"]):
        return data["collection"]
    return data


# ------------------------------------------------------------------ utilitários
def _text(value: Any) -> str:
    if isinstance(value, dict):
        return str(value.get("content") or "")
    return str(value or "")


def _is_var(value: Any) -> bool:
    return isinstance(value, str) and bool(_VAR.fullmatch(value.strip()))


def _example_value(value: Any) -> Any:
    """Valor de exemplo de um parâmetro; variáveis do Postman ({{x}}) não servem de exemplo."""
    if value is None or value == "" or _is_var(value):
        return None
    if isinstance(value, str):
        if re.fullmatch(r"-?\d{1,15}", value):
            return int(value)
        if value in ("true", "false"):
            return value == "true"
    return value


def schema_from_example(value: Any, depth: int = 0) -> dict[str, Any]:
    """JSON Schema deduzido de um valor de exemplo."""
    if depth > 8:
        return {}
    if isinstance(value, bool):
        return {"type": "boolean", "example": value}
    if isinstance(value, int):
        return {"type": "integer", "example": value}
    if isinstance(value, float):
        return {"type": "number", "example": value}
    if value is None:
        return {"type": "string", "nullable": True}
    if isinstance(value, list):
        return {"type": "array", "items": schema_from_example(value[0], depth + 1) if value else {}}
    if isinstance(value, dict):
        return {"type": "object", "properties": {str(k): schema_from_example(v, depth + 1) for k, v in value.items()}}
    text = str(value)
    schema: dict[str, Any] = {"type": "string"}
    if _DATE_TIME.match(text):
        schema["format"] = "date-time"
    elif _DATE.match(text):
        schema["format"] = "date"
    elif _UUID.match(text):
        schema["format"] = "uuid"
    elif _EMAIL.match(text):
        schema["format"] = "email"
    elif text.startswith(("http://", "https://")):
        schema["format"] = "uri"
    if not _is_var(text):
        schema["example"] = text if len(text) <= 200 else text[:200]
    return schema


def _loads_lenient(raw: str) -> Any:
    """json.loads que tolera variáveis do Postman fora de aspas (ex.: "id": {{dealId}})."""
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        pass
    try:
        return json.loads(re.sub(r'(?<!")\{\{\s*([^}]+?)\s*\}\}(?!")', r'"{{\1}}"', raw))
    except (json.JSONDecodeError, TypeError):
        return None


def _header_value(headers: Any, name: str) -> str:
    for h in headers if isinstance(headers, list) else []:
        if isinstance(h, dict) and str(h.get("key", "")).lower() == name:
            return str(h.get("value") or "")
    return ""


# ------------------------------------------------------------------ URL
def _raw_url(url: Any) -> str:
    if isinstance(url, str):
        return url
    if not isinstance(url, dict):
        return ""
    if url.get("raw"):
        return str(url["raw"])
    host = url.get("host") or []
    host = ".".join(host) if isinstance(host, list) else str(host)
    path = url.get("path") or []
    path = "/".join(str(p) for p in path) if isinstance(path, list) else str(path)
    proto = f"{url['protocol']}://" if url.get("protocol") else ""
    return f"{proto}{host}/{path}"


def _split_url(raw: str, variables: dict[str, str]) -> tuple[str, str]:
    """(servidor, caminho) a partir da URL crua da requisição."""
    raw = raw.strip().split("#")[0].split("?")[0]
    server = ""
    lead = re.match(r"^\{\{\s*([^}]+?)\s*\}\}", raw)
    if lead:
        value = variables.get(lead.group(1), "")
        server = value.rstrip("/") if value.startswith(("http://", "https://")) else "{{" + lead.group(1) + "}}"
        raw = raw[lead.end():]
    else:
        m = re.match(r"^(https?://[^/]+)", raw)
        if m:
            server = m.group(1)
            raw = raw[m.end():]
        elif not raw.startswith("/"):
            # host sem protocolo (ex.: api.exemplo.com/v1/x)
            host, _, rest = raw.partition("/")
            if "." in host or host.startswith("localhost"):
                server, raw = f"https://{host}", "/" + rest
    segments = []
    for seg in raw.split("/"):
        if not seg:
            continue
        if seg.startswith(":") and len(seg) > 1:
            seg = "{" + seg[1:] + "}"
        else:
            seg = _VAR.sub(lambda m: "{" + m.group(1) + "}", seg)
        segments.append(seg)
    path = "/" + "/".join(segments)
    if raw.endswith("/") and path != "/":
        path += "/"
    return server, path


# ------------------------------------------------------------------ autenticação
def _auth_scheme(auth: Any) -> dict[str, Any] | None:
    if not isinstance(auth, dict):
        return None
    typ = auth.get("type")
    params = auth.get(typ) if typ else None
    # v2.1: lista de {key, value}; v2.0: dicionário
    if isinstance(params, list):
        values = {str(p.get("key")): p.get("value") for p in params if isinstance(p, dict)}
    else:
        values = params if isinstance(params, dict) else {}
    if typ == "bearer" or typ in ("oauth2", "jwt"):
        return {"type": "http", "scheme": "bearer"}
    if typ == "basic":
        return {"type": "http", "scheme": "basic"}
    if typ == "apikey":
        where = str(values.get("in") or "header")
        return {"type": "apiKey", "name": str(values.get("key") or "x-api-key"), "in": where if where in ("header", "query") else "header"}
    return None


def _auth_from_headers(requests: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Coleções sem 'auth' que mandam a chave à mão no header Authorization."""
    values = [_header_value(r.get("header"), "authorization") for r in requests]
    values = [v for v in values if v]
    if not values:
        return None
    if all(v.lower().startswith("bearer ") for v in values):
        return {"type": "http", "scheme": "bearer"}
    if all(v.lower().startswith("basic ") for v in values):
        return {"type": "http", "scheme": "basic"}
    return {"type": "apiKey", "name": "Authorization", "in": "header"}


# ------------------------------------------------------------------ corpo e respostas
def _request_body(body: Any, headers: Any) -> dict[str, Any] | None:
    if not isinstance(body, dict) or body.get("disabled"):
        return None
    mode = body.get("mode")
    declared = _header_value(headers, "content-type").split(";")[0].strip()
    if mode == "raw":
        raw = str(body.get("raw") or "")
        if not raw.strip():
            return None
        language = str(((body.get("options") or {}).get("raw") or {}).get("language") or "")
        parsed = _loads_lenient(raw) if language in ("", "json") or "json" in declared else None
        if parsed is not None and isinstance(parsed, (dict, list)):
            return {"content": {declared if "json" in declared else "application/json": {"schema": schema_from_example(parsed), "example": parsed}}}
        ct = declared or {"xml": "application/xml", "html": "text/html", "javascript": "application/javascript"}.get(language, "text/plain")
        return {"content": {ct: {"schema": {"type": "string"}, "example": raw}}}
    if mode in ("urlencoded", "formdata"):
        props: dict[str, Any] = {}
        for f in body.get(mode) or []:
            if not isinstance(f, dict) or not f.get("key"):
                continue
            if f.get("type") == "file":
                props[f["key"]] = {"type": "string", "format": "binary"}
            else:
                props[f["key"]] = schema_from_example(_example_value(f.get("value")))
                if props[f["key"]].get("nullable"):
                    props[f["key"]] = {"type": "string"}
            if f.get("description"):
                props[f["key"]]["description"] = _text(f["description"])
        if not props:
            return None
        ct = "application/x-www-form-urlencoded" if mode == "urlencoded" else "multipart/form-data"
        return {"content": {ct: {"schema": {"type": "object", "properties": props}}}}
    if mode == "graphql":
        gql = body.get("graphql") or {}
        example = {"query": gql.get("query", ""), "variables": _loads_lenient(str(gql.get("variables") or "{}")) or {}}
        return {"content": {"application/json": {"schema": schema_from_example(example), "example": example}}}
    return None


def _responses(examples: Any) -> dict[str, Any]:
    """Exemplos salvos no Postman, por status (vazio quando a requisição não tem exemplo salvo)."""
    out: dict[str, Any] = {}
    for ex in examples if isinstance(examples, list) else []:
        if not isinstance(ex, dict):
            continue
        code = str(ex.get("code") or "200")
        if code in out:
            continue
        body = str(ex.get("body") or "")
        ct = _header_value(ex.get("header"), "content-type").split(";")[0].strip()
        parsed = _loads_lenient(body) if body.strip() and (not ct or "json" in ct or ex.get("_postman_previewlanguage") == "json") else None
        entry: dict[str, Any] = {"description": str(ex.get("name") or ex.get("status") or "Resposta")}
        if parsed is not None:
            entry["content"] = {ct or "application/json": {"schema": schema_from_example(parsed), "example": parsed}}
        elif body.strip():
            entry["content"] = {ct or "text/plain": {"schema": {"type": "string"}, "example": body}}
        out[code] = entry
    return out


def _responses_from_text(description: str) -> dict[str, Any]:
    """Respostas escritas na descrição da requisição, para coleções que documentam o retorno no texto
    em vez de salvar exemplos: "**Resposta** `200` (lista)" ou "### Response 201", seguido de um bloco
    de código JSON. Sem status na linha ("**Resposta:**"), vale como 200."""
    out: dict[str, Any] = {}
    for m in _TEXT_RESPONSE.finditer(description.replace("\r\n", "\n")):
        rest, lang, code_text = m.group("rest"), m.group("lang").lower(), m.group("code").strip()
        status = re.search(r"\b([1-5]\d{2})\b", rest)
        if status:
            code = status.group(1)
            rest = rest[: status.start()] + rest[status.end() :]
        elif re.search(r"\w", rest):
            continue  # "Resposta de erro", "Resposta paginada"... sem status não dá para saber qual é
        else:
            code = "200"
        if code in out or not code_text:
            continue
        label = re.sub(r"[*_`]", "", rest).strip(" \t:-–—.")
        if label.startswith("(") and label.endswith(")"):
            label = label[1:-1].strip()
        entry: dict[str, Any] = {"description": (label[:1].upper() + label[1:]) if label else "Resposta"}
        parsed = _loads_lenient(code_text)
        if parsed is not None:
            entry["content"] = {"application/json": {"schema": schema_from_example(parsed), "example": parsed}}
        elif lang in ("", "json", "jsonc", "json5", "js", "javascript") and code_text[:1] in "{[":
            # JSON com "..." ou comentários: vale como exemplo, mas não dá para deduzir o schema
            entry["content"] = {"application/json": {"example": code_text}}
        else:
            continue
        out[code] = entry
    return out


# ------------------------------------------------------------------ conversão
def _walk(items: Any, folders: list[str], out: list[tuple[list[str], dict[str, Any]]], tag_docs: dict[str, str]) -> None:
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        if isinstance(item.get("item"), list):  # pasta
            path = folders + [str(item.get("name") or "Pasta").strip() or "Pasta"]
            if item.get("description"):
                tag_docs[" / ".join(path)] = _text(item["description"])
            _walk(item["item"], path, out, tag_docs)
        elif item.get("request") is not None:
            out.append((folders, item))


def postman_to_openapi(collection: dict[str, Any]) -> dict[str, Any]:
    collection = unwrap(collection)
    info = collection.get("info") or {}
    variables = {
        str(v.get("key")): str(v.get("value") or "")
        for v in collection.get("variable") or [] if isinstance(v, dict) and v.get("key")
    }
    found: list[tuple[list[str], dict[str, Any]]] = []
    tag_docs: dict[str, str] = {}
    _walk(collection.get("item"), [], found, tag_docs)

    requests = []
    for folders, item in found:
        req = item["request"]
        if isinstance(req, str):  # v2.0 permite só a URL
            req = {"method": "GET", "url": req}
        requests.append((folders, item, req))

    scheme = _auth_scheme(collection.get("auth"))
    if not scheme:
        for _, _, req in requests:
            scheme = _auth_scheme(req.get("auth"))
            if scheme:
                break
    if not scheme:
        scheme = _auth_from_headers([req for _, _, req in requests])
    auth_header = scheme["name"].lower() if scheme and scheme.get("type") == "apiKey" and scheme.get("in") == "header" else ""
    auth_query = scheme["name"] if scheme and scheme.get("type") == "apiKey" and scheme.get("in") == "query" else ""

    servers: Counter[str] = Counter()
    paths: dict[str, dict[str, Any]] = {}
    tags: list[str] = []
    tag_paths: dict[str, list[str]] = {}
    merged = 0
    skipped: list[str] = []
    for folders, item, req in requests:
        method = str(req.get("method") or "GET").lower()
        name = str(item.get("name") or "").strip()
        if method not in METHODS:
            skipped.append(f"{method.upper()} {name}")
            continue
        server, path = _split_url(_raw_url(req.get("url")), variables)
        if server:
            servers[server] += 1
        tag = " / ".join(folders) if folders else "Endpoints"
        if tag not in tags:
            tags.append(tag)
            tag_paths[tag] = list(folders) or ["Endpoints"]

        url = req.get("url") if isinstance(req.get("url"), dict) else {}
        params: list[dict[str, Any]] = []
        path_vars = {str(v.get("key")): v for v in url.get("variable") or [] if isinstance(v, dict) and v.get("key")}
        for name_ in re.findall(r"\{([^}]+)\}", path):
            v = path_vars.get(name_, {})
            schema = schema_from_example(_example_value(v.get("value")))
            if schema.get("nullable"):
                schema = {"type": "string"}
            params.append({"name": name_, "in": "path", "required": True, "description": _text(v.get("description")), "schema": schema})
        for q in url.get("query") or []:
            if not isinstance(q, dict) or not q.get("key") or q["key"] == auth_query:
                continue
            schema = schema_from_example(_example_value(q.get("value")))
            if schema.get("nullable"):
                schema = {"type": "string"}
            params.append({"name": q["key"], "in": "query", "required": False, "description": _text(q.get("description")), "schema": schema})
        for h in req.get("header") or []:
            if not isinstance(h, dict) or not h.get("key"):
                continue
            key = str(h["key"])
            if key.lower() in SKIP_HEADERS or key.lower() == auth_header:
                continue
            schema = schema_from_example(_example_value(h.get("value")))
            if schema.get("nullable"):
                schema = {"type": "string"}
            params.append({"name": key, "in": "header", "required": not h.get("disabled"), "description": _text(h.get("description")), "schema": schema})

        description = _text(req.get("description"))
        responses = _responses(item.get("response"))
        # Exemplo salvo no Postman tem prioridade; a resposta escrita na descrição completa o que faltar.
        for code, r in _responses_from_text(description).items():
            responses.setdefault(code, r)
        op: dict[str, Any] = {"tags": [tag], "summary": name or f"{method.upper()} {path}", "parameters": params, "responses": responses or {"200": {"description": "OK"}}}
        if description:
            op["description"] = description
        body = _request_body(req.get("body"), req.get("header"))
        if body:
            op["requestBody"] = body
        if _auth_scheme(req.get("auth")) is None and isinstance(req.get("auth"), dict) and req["auth"].get("type") == "noauth":
            op["security"] = []

        existing = paths.setdefault(path, {}).get(method)
        if existing:
            # Mesma rota com variações (ex.: filtros diferentes): junta parâmetros e respostas.
            merged += 1
            known = {(p["name"], p["in"]) for p in existing["parameters"]}
            existing["parameters"] += [p for p in params if (p["name"], p["in"]) not in known]
            for code, r in op["responses"].items():
                existing["responses"].setdefault(code, r)
            if "requestBody" not in existing and body:
                existing["requestBody"] = body
            continue
        paths[path][method] = op

    spec: dict[str, Any] = {
        "openapi": "3.0.3",
        "info": {"title": str(info.get("name") or "Coleção do Postman"), "version": str(info.get("version") or "1.0"), "description": _text(info.get("description"))},
        "tags": [
            {"name": t, **({"x-docly-path": tag_paths[t]} if len(tag_paths[t]) > 1 else {}), **({"description": tag_docs[t]} if t in tag_docs else {})}
            for t in tags
        ],
        "paths": paths,
        "x-docly-source": "postman",
        "x-docly-warnings": [],
    }
    real_servers = [s for s, _ in servers.most_common() if s.startswith("http")]
    if real_servers:
        spec["servers"] = [{"url": s} for s in real_servers[:5]]
    unresolved = [s for s in servers if not s.startswith("http")]
    if unresolved and not real_servers:
        spec["x-docly-warnings"].append(
            f"A URL base usa a variável {unresolved[0]}, que não tem valor na coleção. Configure a URL base em Configurações > API e Try It."
        )
    if scheme:
        spec["components"] = {"securitySchemes": {"auth": scheme}}
        spec["security"] = [{"auth": []}]
    if merged:
        spec["x-docly-warnings"].append(f"{merged} requisição(ões) com o mesmo método e caminho foram unidas em um só endpoint.")
    if skipped:
        spec["x-docly-warnings"].append("Ignoradas por usar método sem suporte: " + ", ".join(skipped[:5]))
    return spec
