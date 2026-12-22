from functools import wraps
from flask import abort
from flask_login import current_user
from cryptography.fernet import Fernet
from config import Config

cipher = Fernet(Config.FERNET_KEY.encode())

def encrypt_data(plain_text: str) -> str:
    if not plain_text:
        return ""
    return cipher.encrypt(plain_text.encode('utf-8')).decode('utf-8')

def decrypt_data(cipher_text: str) -> str:
    if not cipher_text:
        return ""
    return cipher.decrypt(cipher_text.encode('utf-8')).decode('utf-8')

def mask_address(plain_address: str) -> str:
    if len(plain_address) <= 10:
        return "*** [СКРЫТО ПОЛИТИКОЙ ИБ] ***"
    return plain_address[:10] + "****** [Скрыто]"

# Декоратор ролевого разграничения доступа (RBAC)
def role_required(*allowed_roles):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if not current_user.is_authenticated:
                abort(401)
            if current_user.role not in allowed_roles:
                # Логируем попытку обхода прав доступа (например, подмену URL)
                from models import SecurityLog, db
                log = SecurityLog(
                    actor=current_user.username,
                    action=f"Попытка доступа к запрещенному ресурсу (роль {current_user.role})",
                    status="BLOCKED_RBAC"
                )
                db.session.add(log)
                db.session.commit()
                abort(403)
            return f(*args, **kwargs)
        return decorated_function
    return decorator
