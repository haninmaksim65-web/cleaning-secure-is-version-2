import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    SECRET_KEY = os.getenv('SECRET_KEY') or 'super-secret-key-12345'
    FERNET_KEY = os.getenv('FERNET_KEY') or 'ZmDfcTF7_60GrrY167zsiPd67pEvs0aGOv2oasOM1Pg='
    SQLALCHEMY_DATABASE_URI = os.getenv('DATABASE_URL')
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Требование из методички: безопасность сессий и cookies
    SESSION_COOKIE_HTTPONLY = True      # Защита от кражи cookie через XSS (JS)
    SESSION_COOKIE_SAMESITE = 'Lax'     # Защита от CSRF
    SESSION_COOKIE_SECURE = False       # Поставить True при запуске по HTTPS
    WTF_CSRF_ENABLED = True             # Обязательная проверка CSRF-токенов в формах
    SEND_FILE_MAX_AGE_DEFAULT = 31536000
