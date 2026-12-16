"""Sincronização pelo CI: o pipeline da API envia a especificação e a documentação se atualiza sozinha.

    curl -X POST "$DOCLY_URL/api/sync/meu-projeto" \\
         -H "Authorization: Bearer $DOCLY_SYNC_KEY" \\
         --data-binary @openapi.yaml

Aceita OpenAPI 3, Swagger 2 e coleções do Postman. Valem as regras de exclusão do projeto.
"""

import hmac
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..middleware import rate_limit
from ..models import Project
from ..schemas import ImportResult
from ..utils import resolve_version
from .projects import MAX_SPEC_BYTES, hash_sync_key, run_import

router = APIRouter(prefix="/api/sync", tags=["sync"])


def _key_from(request: Request) -> str:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return request.headers.get("x-docly-key", "").strip()


@router.post("/{slug}", response_model=ImportResult, dependencies=[Depends(rate_limit("public_write"))])
async def ci_sync(
    slug: str,
    request: Request,
    version: str | None = None,
    mode: str = "sync",
    changelog: bool = True,
    dry_run: bool = False,
    db: Session = Depends(get_db),
):
    key = _key_from(request)
    project = db.scalar(select(Project).where(Project.slug == slug))
    # Mesma resposta para projeto inexistente e chave errada, para não revelar quais projetos existem.
    if not key or not project or not project.sync_key_hash or not hmac.compare_digest(project.sync_key_hash, hash_sync_key(key)):
        raise HTTPException(401, "Chave de sincronização inválida. Gere uma em Importar e exportar > Sincronização automática.")
    raw = await request.body()
    if not raw.strip():
        raise HTTPException(400, "Envie a especificação no corpo da requisição (ex.: --data-binary @openapi.yaml).")
    if len(raw) > MAX_SPEC_BYTES:
        raise HTTPException(400, "Especificação maior que 15 MB.")
    target = resolve_version(project, version, include_hidden=True)
    result = run_import(db, project, target, raw, mode=mode, create_changelog=changelog, dry_run=dry_run)
    if not dry_run:
        project.synced_at = datetime.now(timezone.utc)
        db.commit()
    return result
