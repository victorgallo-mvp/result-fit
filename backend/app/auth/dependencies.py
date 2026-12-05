import time
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from bson import ObjectId
from app.auth.jwt_handler import decode_token
from app.database import get_db

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")

# O servidor fica longe do banco: cada ida ao Mongo custa ~180ms. Conferir o usuário
# em toda requisição dobrava o tempo das telas, então guardamos por 1 minuto.
_USER_TTL = 60
_user_cache: dict[str, tuple[float, dict]] = {}


def invalidate_user_cache(user_id=None):
    """Chamar depois de alterar o usuário, senão /auth/me devolve dado velho."""
    if user_id is None:
        _user_cache.clear()
    else:
        _user_cache.pop(str(user_id), None)


async def get_current_user(token: str = Depends(oauth2_scheme)):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Token inválido ou expirado",
        headers={"WWW-Authenticate": "Bearer"},
    )
    payload = decode_token(token)
    if not payload:
        raise credentials_exception

    user_id = payload.get("sub")
    if not user_id:
        raise credentials_exception

    cached = _user_cache.get(user_id)
    if cached and cached[0] > time.monotonic():
        return cached[1]

    db = get_db()
    user = await db.users.find_one({"_id": ObjectId(user_id), "active": True})
    if not user:
        _user_cache.pop(user_id, None)
        raise credentials_exception

    _user_cache[user_id] = (time.monotonic() + _USER_TTL, user)
    return user
