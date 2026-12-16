from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .config import SECRET_KEY, TOKEN_EXPIRE_HOURS
from .database import get_db
from .models import Project, User

ALGORITHM = "HS256"
_bearer = HTTPBearer(auto_error=False)

ROLE_RANK = {"viewer": 0, "editor": 1, "admin": 2, "owner": 3}
ROLE_LABELS = {"viewer": "leitor", "editor": "editor", "admin": "administrador", "owner": "dono"}


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), password_hash.encode())
    except ValueError:
        return False


def create_token(user_id: int) -> str:
    payload = {
        "sub": str(user_id),
        "iat": datetime.now(timezone.utc),
        "exp": datetime.now(timezone.utc) + timedelta(hours=TOKEN_EXPIRE_HOURS),
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def _user_from_credentials(creds: HTTPAuthorizationCredentials | None, db: Session) -> User | None:
    if not creds:
        return None
    try:
        payload = jwt.decode(creds.credentials, SECRET_KEY, algorithms=[ALGORITHM])
        user_id = int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        return None
    return db.get(User, user_id)


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer), db: Session = Depends(get_db)
) -> User:
    user = _user_from_credentials(creds, db)
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sessão expirada ou inválida. Faça login novamente.")
    return user


def get_optional_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer), db: Session = Depends(get_db)
) -> User | None:
    return _user_from_credentials(creds, db)


def project_role(project: Project, user: User | None) -> str | None:
    """Papel no projeto: "owner" para quem está logado, None para visitantes.

    O Docly usa uma conta única de administrador (criada com `python -m app.manage criar-admin`):
    quem entra vê e edita todos os projetos, inclusive os privados. Visitantes só veem o que é público.
    """
    return "owner" if user else None


def has_role(role: str | None, min_role: str) -> bool:
    return role is not None and ROLE_RANK.get(role, -1) >= ROLE_RANK[min_role]


def require_project(project_id: int, user: User, db: Session, min_role: str = "editor") -> Project:
    """Carrega o projeto exigindo um papel mínimo. Sem acesso algum → 404 (não revela existência)."""
    project = db.get(Project, project_id)
    role = project_role(project, user) if project else None
    if not project or role is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Projeto não encontrado")
    if not has_role(role, min_role):
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"Esta ação exige papel de {ROLE_LABELS[min_role]} ou superior.")
    return project
