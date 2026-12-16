"""Servidor MCP (Model Context Protocol) por documentação, via Streamable HTTP sem estado.

Assistentes de IA (Claude, Cursor, etc.) conectam em /mcp/<projeto> e usam as ferramentas
para buscar e ler a documentação publicada.
"""

from typing import Any

from ..config import PUBLIC_APP_URL
from ..models import Project, Version
from ..utils import score_page, search_terms, strip_markdown
from .corpus import page_markdown, page_url, published_pages, reader_page_titles

PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")

TOOLS = [
    {
        "name": "search_docs",
        "description": "Busca guias e endpoints na documentação pelo texto informado. Retorna títulos, caminhos e trechos.",
        "inputSchema": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "Termos de busca, ex.: 'criar cliente' ou '/customers'"}},
            "required": ["query"],
        },
    },
    {
        "name": "get_page",
        "description": "Retorna o conteúdo completo de uma página em markdown (inclui parâmetros, corpo e respostas de endpoints).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "section": {"type": "string", "enum": ["guides", "reference"]},
                "slug": {"type": "string", "description": "Slug da página, obtido em search_docs ou list_pages"},
            },
            "required": ["section", "slug"],
        },
    },
    {
        "name": "list_pages",
        "description": "Lista todas as páginas publicadas: guias e endpoints (método, caminho e slug).",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def _result(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _error(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def _text(text: str, is_error: bool = False) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


def _call_tool(project: Project, version: Version, name: str, args: dict[str, Any]) -> dict[str, Any]:
    pages = published_pages(project, version)
    titles = reader_page_titles(project, version)
    if name == "list_pages":
        lines = []
        for p in pages:
            route = f"{p.method.upper()} {p.path} — " if p.kind == "endpoint" else ""
            lines.append(f"- [{p.section}/{p.slug}] {route}{titles.get(p.id, p.title)}")
        return _text("\n".join(lines) or "Nenhuma página publicada.")
    if name == "search_docs":
        query = str(args.get("query") or "").strip()
        if not query:
            return _text("Informe o parâmetro 'query'.", True)
        terms = search_terms(query) or [query.lower()]
        scored = sorted(((score_page(p, terms), p) for p in pages), key=lambda x: x[0], reverse=True)
        hits = [p for s, p in scored if s > 0][:8]
        if not hits:
            return _text(f"Nada encontrado para '{query}'.")
        out = []
        for p in hits:
            route = f"{p.method.upper()} {p.path}\n" if p.kind == "endpoint" else ""
            snippet = strip_markdown(p.content)[:220]
            out.append(f"## {titles.get(p.id, p.title)}\nsection={p.section} slug={p.slug}\n{route}{PUBLIC_APP_URL}{page_url(project, p, version)}\n{snippet}")
        return _text("\n\n".join(out))
    if name == "get_page":
        section, slug = args.get("section"), args.get("slug")
        page = next((p for p in pages if p.section == section and p.slug == slug), None)
        if not page:
            return _text(f"Página {section}/{slug} não encontrada. Use search_docs ou list_pages.", True)
        return _text(page_markdown(page, project.base_url, title=titles.get(page.id)) + f"\n\nFonte: {PUBLIC_APP_URL}{page_url(project, page, version)}")
    return _text(f"Ferramenta desconhecida: {name}", True)


def handle_message(project: Project, version: Version, msg: dict[str, Any]) -> dict[str, Any] | None:
    """Processa uma mensagem JSON-RPC. Notificações (sem id) não têm resposta."""
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or "method" not in msg:
        return _error(msg.get("id") if isinstance(msg, dict) else None, -32600, "Requisição inválida")
    req_id = msg.get("id")
    method = msg["method"]
    params = msg.get("params") or {}
    if req_id is None:
        return None  # notifications/initialized, notifications/cancelled etc.
    if not isinstance(params, dict):
        return _error(req_id, -32602, "params precisa ser um objeto")
    if method == "initialize":
        requested = params.get("protocolVersion")
        return _result(req_id, {
            "protocolVersion": requested if requested in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": f"{project.slug}-docs", "title": f"Documentação {project.name}", "version": version.name},
            "instructions": f"Documentação da API {project.name}. Use search_docs para encontrar páginas e get_page para ler o conteúdo completo antes de responder.",
        })
    if method == "ping":
        return _result(req_id, {})
    if method == "tools/list":
        return _result(req_id, {"tools": TOOLS})
    if method == "tools/call":
        name = params.get("name")
        if name not in {t["name"] for t in TOOLS}:
            return _error(req_id, -32602, f"Ferramenta desconhecida: {name}")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            return _error(req_id, -32602, "arguments precisa ser um objeto")
        return _result(req_id, _call_tool(project, version, name, arguments))
    if method in ("resources/list", "prompts/list"):
        return _result(req_id, {method.split("/")[0]: []})
    return _error(req_id, -32601, f"Método não suportado: {method}")
