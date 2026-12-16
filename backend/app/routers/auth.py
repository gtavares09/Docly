from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import SEED_DEMO
from ..database import get_db
from ..middleware import rate_limit
from ..models import User
from ..schemas import AuthOut, ChangePasswordIn, LoginIn, UpdateMeIn, UserOut
from ..security import create_token, get_current_user, hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])

# Hash fixo para comparar quando o e-mail não existe (tempo de resposta parecido; evita enumerar contas)
_DUMMY_HASH = hash_password("senha-que-nunca-sera-usada")


@router.get("/config")
def auth_config():
    # demo_login: o botão "Entrar como demo" só aparece quando a conta de demonstração existe.
    return {"demo_login": SEED_DEMO}


@router.post("/login", response_model=AuthOut, dependencies=[Depends(rate_limit("auth"))])
def login(data: LoginIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == data.email.strip().lower()))
    ok = verify_password(data.password, user.password_hash if user else _DUMMY_HASH)
    if not user or not ok:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "E-mail ou senha incorretos.")
    return AuthOut(token=create_token(user.id), user=UserOut.model_validate(user))


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


@router.patch("/me", response_model=UserOut)
def update_me(data: UpdateMeIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    user.name = data.name.strip()
    db.commit()
    return user


@router.post("/password", status_code=204, dependencies=[Depends(rate_limit("auth"))])
def change_password(data: ChangePasswordIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not verify_password(data.current_password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "A senha atual está incorreta.")
    user.password_hash = hash_password(data.new_password)
    db.commit()
