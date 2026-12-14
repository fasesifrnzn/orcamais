import base64
import hashlib
import os
from cryptography.fernet import Fernet, InvalidToken


def _fernet():
    secret = os.getenv("SECRET_KEY", "").strip()
    if len(secret) < 32 or secret == "troque-esta-chave":
        raise RuntimeError("Configure SECRET_KEY forte no ambiente antes de armazenar tokens SUAP.")
    key = base64.urlsafe_b64encode(hashlib.sha256((secret + "|orca-suap-token-v1").encode()).digest())
    return Fernet(key)


def encrypt_token(token: str) -> str:
    return _fernet().encrypt(token.encode()).decode()


def decrypt_token(value: str) -> str:
    try:
        return _fernet().decrypt(value.encode()).decode()
    except (InvalidToken, ValueError, TypeError):
        raise RuntimeError("Não foi possível descriptografar o token SUAP. Faça login novamente.")
