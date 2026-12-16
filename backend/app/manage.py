"""Comandos de administração do Docly.

O Docly usa uma conta única de administrador: quem entra com ela vê e edita tudo, inclusive as
documentações privadas. Criar a conta (ou trocar a senha dela). A senha é pedida no terminal:

    uv run python -m app.manage criar-admin voce@empresa.com "Seu Nome"

No servidor, com Docker:

    docker compose exec backend python -m app.manage criar-admin voce@empresa.com "Seu Nome"

Rodar de novo para um e-mail que já existe troca a senha (não há "esqueci a senha" por e-mail).
"""

import argparse
import getpass
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import AUTO_MIGRATE
from .database import SessionLocal
from .models import User
from .schemas import _clean_email
from .security import hash_password


def create_admin(db: Session, email: str, name: str, password: str | None) -> tuple[User, bool]:
    """Cria a conta de administrador, ou troca a senha dela se já existir (e vier uma senha)."""
    email = _clean_email(email)
    user = db.scalar(select(User).where(User.email == email))
    created = user is None
    if created:
        if not password:
            raise ValueError("Informe uma senha para a conta nova.")
        user = User(email=email, name=name.strip() or email.split("@")[0], password_hash=hash_password(password))
        db.add(user)
    elif password:
        user.password_hash = hash_password(password)
    db.commit()
    db.refresh(user)
    return user, created


def _ask_password(optional: bool) -> str | None:
    hint = " (Enter para manter a atual)" if optional else ""
    while True:
        password = getpass.getpass(f"Senha{hint}: ")
        if optional and not password:
            return None
        if len(password) < 8:
            print("A senha precisa ter pelo menos 8 caracteres.")
            continue
        if getpass.getpass("Repita a senha: ") != password:
            print("As senhas não conferem.")
            continue
        return password


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.manage", description="Administração do Docly")
    sub = parser.add_subparsers(dest="command", required=True)
    cmd = sub.add_parser("criar-admin", help="cria a conta de administrador ou troca a senha dela")
    cmd.add_argument("email")
    cmd.add_argument("nome", nargs="?", default="")
    args = parser.parse_args(argv)

    try:
        email = _clean_email(args.email)
    except ValueError:
        print(f"E-mail inválido: {args.email}", file=sys.stderr)
        return 2

    if AUTO_MIGRATE:
        from .main import run_migrations

        run_migrations()

    with SessionLocal() as db:
        exists = db.scalar(select(User.id).where(User.email == email)) is not None
        password = _ask_password(optional=exists)
        user, created = create_admin(db, email, args.nome, password)
    print(f"{'Conta criada' if created else 'Senha atualizada'}: {user.email}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
