from datetime import datetime
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from security import encrypt_data, decrypt_data

db = SQLAlchemy()

class User(UserMixin, db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(128), nullable=False)  # Bcrypt hash + salt
    role = db.Column(db.String(20), nullable=False, default='client')  # guest, client, cleaner, admin
    _phone_encrypted = db.Column("phone_encrypted", db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    @property
    def phone(self):
        if not self._phone_encrypted:
            return ""
        try:
            return decrypt_data(self._phone_encrypted)
        except Exception:
            return "[Ошибка дешифрования]"
        return decrypt_data(self._phone_encrypted) if self._phone_encrypted else ""

    @phone.setter
    def phone(self, value):
        self._phone_encrypted = encrypt_data(value)

class CleanerProfile(db.Model):
    __tablename__ = 'cleaner_profiles'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), unique=True, nullable=False)
    full_name = db.Column(db.String(120), nullable=False)
    specialization = db.Column(db.String(150), nullable=False)
    rating = db.Column(db.Float, default=5.0)
    completed_orders = db.Column(db.Integer, default=0)
    is_verified = db.Column(db.Boolean, default=True)  # Проверка службой безопасности

    user = db.relationship('User', backref=db.backref('cleaner_profile', uselist=False))

class Order(db.Model):
    __tablename__ = 'orders'
    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    cleaner_id = db.Column(db.Integer, db.ForeignKey('cleaner_profiles.id'), nullable=False, index=True)
    cleaning_type = db.Column(db.String(30), nullable=False)  # standard, deep, post_repair
    area_sqm = db.Column(db.Float, nullable=False)
    has_windows = db.Column(db.Boolean, default=False)
    has_pets = db.Column(db.Boolean, default=False)
    scheduled_date = db.Column(db.Date, nullable=False, index=True)
    total_cost = db.Column(db.Float, nullable=False)
    status = db.Column(db.String(30), default='В работе')  # В работе, Выполнен, Отменен
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Шифруемое поле персональных данных (адрес клиента)
    _address_encrypted = db.Column("address_encrypted", db.Text, nullable=False)

    client = db.relationship('User', foreign_keys=[client_id])
    cleaner = db.relationship('CleanerProfile', foreign_keys=[cleaner_id])

    @property
    def address(self):
        return decrypt_data(self._address_encrypted)

    @address.setter
    def address(self, plain_address):
        self._address_encrypted = encrypt_data(plain_address)

class SecurityLog(db.Model):
    __tablename__ = 'security_logs'
    id = db.Column(db.Integer, primary_key=True)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    actor = db.Column(db.String(64), nullable=False)
    action = db.Column(db.String(255), nullable=False)
    status = db.Column(db.String(30), nullable=False)  # SUCCESS, FAILED, BLOCKED_RBAC

