from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, flash, abort
from flask_bcrypt import Bcrypt
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from flask_wtf.csrf import CSRFProtect
from config import Config
from models import db, User, CleanerProfile, Order, SecurityLog
from security import role_required, mask_address
from sqlalchemy.orm import joinedload
import re

app = Flask(__name__)
app.config.from_object(Config)

db.init_app(app)
bcrypt = Bcrypt(app)
csrf = CSRFProtect(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))

def log_event(actor: str, action: str, status: str):
    db.session.add(SecurityLog(actor=actor, action=action, status=status))
    db.session.commit()

# Калькулятор стоимости уборки
def calculate_cleaning_cost(cleaning_type: str, area: float, windows: bool, pets: bool) -> float:
    rates = {'standard': 60.0, 'deep': 110.0, 'post_repair': 160.0}
    total = area * rates.get(cleaning_type, 60.0)
    if windows:
        total += 1500.0
    if pets:
        total *= 1.15
    return round(total, 2)

# Главная страница: калькулятор + профили клинеров (доступно всем, включая Гостя)
@app.route('/', methods=['GET', 'POST'])
def index():
    price = None
    if request.method == 'POST':
        c_type = request.form.get('cleaning_type', 'standard')
        area_raw = request.form.get('area', '').strip()
        if not area_raw.isdigit() or len(area_raw) > 3 or int(area_raw) > 500:
            flash('Не более 500', 'danger')
            return redirect(url_for('index'))
        if int(area_raw) < 10:
            flash('Не менее 10', 'danger')
            return redirect(url_for('index'))
        area = float(area_raw)
        windows = bool(request.form.get('windows'))
        pets = bool(request.form.get('pets'))
        price = calculate_cleaning_cost(c_type, area, windows, pets)

    cleaners = CleanerProfile.query.order_by(CleanerProfile.id.asc()).all()
    return render_template('index.html', price=price, cleaners=cleaners)

# Регистрация с хешированием пароля (Bcrypt) и шифрованием телефона
@app.route('/register', methods=['GET', 'POST'])
def register():
    
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        phone = request.form.get('phone', '').strip()
        if not re.match(r'^[a-zA-Z0-9_]{3,32}$', username):
            flash('Логин должен содержать от 3 до 32 латинских букв, цифр или "_".', 'danger')
            return redirect(url_for('register'))

        if not re.match(r'^\+?[0-9\s\-\(\)]{10,18}$', phone):
            flash('Введите корректный номер телефона (10–18 цифр).', 'danger')
            return redirect(url_for('register'))

        if len(password) < 6:
            flash('Пароль должен содержать не менее 6 символов.', 'danger')
            return redirect(url_for('register'))

        if User.query.filter_by(username=username).first():
            flash('Пользователь с таким логином уже существует.', 'danger')
            return redirect(url_for('register'))

        pw_hash = bcrypt.generate_password_hash(password).decode('utf-8')
        new_user = User(username=username, password_hash=pw_hash, role='client')
        new_user.phone = phone  # Автоматически шифруется через setter
        db.session.add(new_user)
        db.session.commit()

        log_event(username, "Регистрация нового клиента (пароль Bcrypt, телефон зашифрован)", "SUCCESS")
        flash('Регистрация успешна! Войдите в систему.', 'success')
        return redirect(url_for('login'))
    return render_template('register.html')

# Аутентификация
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        user = User.query.filter_by(username=username).first()

        if user and bcrypt.check_password_hash(user.password_hash, password):
            login_user(user)
            log_event(username, "Вход в систему", "SUCCESS")
            return redirect(url_for('index'))
        else:
            log_event(username or "Unknown", "Неудачная попытка входа", "FAILED")
            flash('Неверный логин или пароль.', 'danger')
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    log_event(current_user.username, "Выход из системы", "SUCCESS")
    logout_user()
    return redirect(url_for('index'))

# Оформление заказа: выбор даты, клинера, шифрование адреса (только для роли Client)
@app.route('/order/new', methods=['GET', 'POST'])
@login_required
@role_required('client')
def create_order():
    cleaners = CleanerProfile.query.all()
    if request.method == 'POST':
        cleaner_id = int(request.form.get('cleaner_id'))
        date_str = request.form.get('scheduled_date')
        c_type = request.form.get('cleaning_type')
        area = float(request.form.get('area'))
        windows = bool(request.form.get('windows'))
        pets = bool(request.form.get('pets'))
        plain_address = request.form.get('address', '').strip()

        try:
            sched_date = datetime.strptime(date_str, '%Y-%m-%d').date()
        except ValueError:
            flash('Некорректный формат даты.', 'danger')
            return redirect(url_for('create_order'))

        if sched_date < datetime.now().date():
            flash('Нельзя оформить заказ на прошедшую дату. Выберите сегодняшнюю или будущую дату.', 'danger')
            return redirect(url_for('create_order'))
        # Проверка занятости выбранного клинера на указанную дату
        busy = Order.query.filter(
            Order.cleaner_id == cleaner_id,
            Order.scheduled_date == sched_date,
            Order.status != 'Отменен'
        ).first()
        if busy:
            flash('Выбранный клинер уже занят на эту дату. Выберите другой день или специалиста.', 'warning')
            return redirect(url_for('create_order'))

        cost = calculate_cleaning_cost(c_type, area, windows, pets)
        order = Order(
            client_id=current_user.id,
            cleaner_id=cleaner_id,
            cleaning_type=c_type,
            area_sqm=area,
            has_windows=windows,
            has_pets=pets,
            scheduled_date=sched_date,
            total_cost=cost
        )
        order.address = plain_address  # Шифрование Fernet перед записью в PostgreSQL

        db.session.add(order)
        db.session.commit()
        log_event(current_user.username, f"Создан заказ #{order.id} (адрес зашифрован AES-128/Fernet)", "SUCCESS")
        flash(f'Заказ #{order.id} оформлен! Стоимость: {cost} руб.', 'success')
        return redirect(url_for('order_history'))

    today_str = datetime.now().strftime('%Y-%m-%d')
    return render_template('order_new.html', cleaners=cleaners, min_date=today_str)

# Защищенная история заказов (RBAC + защита от IDOR + защита от инсайдеров)
@app.route('/history')
@login_required
def order_history():
    orders_view = []
    if current_user.role == 'client':
        # Клиент видит ТОЛЬКО свои заказы (защита от IDOR)
        raw_orders = Order.query.filter_by(client_id=current_user.id).order_by(Order.scheduled_date.desc()).limit(25).all()
        for o in raw_orders:
            orders_view.append((o, o.address))

    elif current_user.role == 'cleaner':
        # Клинер видит ТОЛЬКО назначенные ему заказы; адрес виден только для активного выезда
        profile = current_user.cleaner_profile
        raw_orders = Order.query.filter_by(cleaner_id=profile.id).order_by(Order.scheduled_date.desc()).limit(100).all() if profile else []
        for o in raw_orders:
            addr = o.address if o.status == 'В работе' else mask_address(o.address)
            orders_view.append((o, addr))

    elif current_user.role == 'admin':
        # Админ видит заказы для контроля, но адреса НЕ расшифровываются (принцип минимизации привилегий)
        raw_orders = Order.query.order_by(Order.id.desc()).limit(25).all()
        for o in raw_orders:
            orders_view.append((o, f"[ЗАШИФРОВАНО: {o._address_encrypted[:24]}...]"))

    log_event(current_user.username, "Просмотр истории заказов", "SUCCESS")
    return render_template('history.html', orders_view=orders_view)
@app.route('/cleaner/dashboard')
@login_required
@role_required('cleaner')
def cleaner_dashboard():
    profile = CleanerProfile.query.filter_by(user_id=current_user.id).first()
    if not profile:
        flash('Профиль клинера не найден. Обратитесь к администратору.', 'danger')
        return redirect(url_for('index'))

    orders = Order.query.filter_by(cleaner_id=profile.id).order_by(Order.scheduled_date.desc()).all()
    orders_view = []
    for o in orders:
        # Активный заказ — адрес открыт, выполненный — замаскирован
        addr = o.address if o.status == 'В работе' else mask_address(o.address)
        orders_view.append((o, addr))

    return render_template('cleaner_dashboard.html', profile=profile, orders_view=orders_view)


# Завершение активного заказа клинером (с автоматическим маскированием адреса)
@app.route('/cleaner/order/<int:order_id>/complete', methods=['POST'])
@login_required
@role_required('cleaner')
def complete_order(order_id):
    profile = CleanerProfile.query.filter_by(user_id=current_user.id).first()
    order = db.session.get(Order, order_id)

    # Защита от IDOR: клинер может завершить только свой активный заказ
    if not profile or not order or order.cleaner_id != profile.id:
        log_event(current_user.username, f"Попытка изменить чужой заказ #{order_id}", "BLOCKED_RBAC")
        abort(403)

    if order.status == 'В работе':
        order.status = 'Выполнен'
        profile.completed_orders = (profile.completed_orders or 0) + 1
        db.session.commit()
        log_event(current_user.username, f"Заказ #{order.id} выполнен; адрес замаскирован", "SUCCESS")
        flash(f'Заказ #{order.id} отмечен как выполненный! Адрес клиента автоматически скрыт.', 'success')

    return redirect(url_for('cleaner_dashboard'))
# Журнал аудита безопасности (ТОЛЬКО для роли Admin)
@app.route('/audit')
@login_required
@role_required('admin')
def security_audit():
    logs = SecurityLog.query.order_by(SecurityLog.timestamp.desc()).limit(200).all()
    return render_template('audit.html', logs=logs)
@app.route('/admin/cleaners', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def manage_cleaners():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        phone = request.form.get('phone', '').strip()
        full_name = request.form.get('full_name', '').strip()
        specialization = request.form.get('specialization', '').strip()
        rating = float(request.form.get('rating', 5.0))

        if User.query.filter_by(username=username).first():
            flash('Пользователь с таким логином уже существует.', 'danger')
            return redirect(url_for('manage_cleaners'))

        # 1. Создаем учетную запись сотрудника с хешированием пароля и шифрованием телефона
        pw_hash = bcrypt.generate_password_hash(password).decode('utf-8')
        new_user = User(username=username, password_hash=pw_hash, role='cleaner')
        new_user.phone = phone
        db.session.add(new_user)
        db.session.flush()  # Получаем ID нового пользователя до коммита

        # 2. Создаем профиль клинера
        profile = CleanerProfile(
            user_id=new_user.id,
            full_name=full_name,
            specialization=specialization,
            rating=rating,
            completed_orders=0,
            is_verified=True
        )
        db.session.add(profile)
        db.session.commit()

        log_event(current_user.username, f"Добавлен сотрудник: {full_name} (логин: {username})", "SUCCESS")
        flash(f'Сотрудник «{full_name}» успешно добавлен и допущен к работе!', 'success')
        return redirect(url_for('manage_cleaners'))

    cleaners = CleanerProfile.query.all()
    return render_template('admin_cleaners.html', cleaners=cleaners)


@app.route('/admin/cleaners/delete/<int:cleaner_id>', methods=['POST'])
@login_required
@role_required('admin')
def delete_cleaner(cleaner_id):
    profile = db.session.get(CleanerProfile, cleaner_id)
    if not profile:
        flash('Сотрудник не найден.', 'danger')
        return redirect(url_for('manage_cleaners'))

    # Проверяем, есть ли у сотрудника заказы в базе (чтобы не нарушить целостность БД)
    has_orders = Order.query.filter_by(cleaner_id=profile.id).first()
    if has_orders:
        flash(f'Нельзя удалить сотрудника «{profile.full_name}», так как за ним закреплены заказы в истории.', 'warning')
        log_event(current_user.username, f"Отклонено удаление сотрудника {profile.full_name} (есть связанные заказы)", "WARNING")
        return redirect(url_for('manage_cleaners'))

    user = db.session.get(User, profile.user_id)
    full_name = profile.full_name

    db.session.delete(profile)
    if user:
        db.session.delete(user)
    db.session.commit()

    log_event(current_user.username, f"Удален сотрудник: {full_name}", "SUCCESS")
    flash(f'Сотрудник «{full_name}» и его учетная запись удалены из системы.', 'success')
    return redirect(url_for('manage_cleaners'))

@app.route('/admin/cleaners/edit/<int:cleaner_id>', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def edit_cleaner(cleaner_id):
    profile = db.session.get(CleanerProfile, cleaner_id)
    if not profile:
        flash('Сотрудник не найден.', 'danger')
        return redirect(url_for('manage_cleaners'))

    if request.method == 'POST':
        profile.full_name = request.form.get('full_name', '').strip()
        profile.specialization = request.form.get('specialization', '').strip()
        profile.rating = float(request.form.get('rating', profile.rating))
        profile.is_verified = bool(request.form.get('is_verified'))

        # Если администратор ввел новый пароль — обновляем Bcrypt-хеш
        new_password = request.form.get('new_password', '').strip()
        if new_password and profile.user:
            profile.user.password_hash = bcrypt.generate_password_hash(new_password).decode('utf-8')

        # Если обновлен телефон — перешифровываем через Fernet
        new_phone = request.form.get('phone', '').strip()
        if new_phone and profile.user:
            profile.user.phone = new_phone

        db.session.commit()
        log_event(current_user.username, f"Изменены данные сотрудника #{profile.id} ({profile.full_name})", "SUCCESS")
        flash(f'Данные сотрудника «{profile.full_name}» успешно обновлены!', 'success')
        return redirect(url_for('manage_cleaners'))

    return render_template('admin_cleaner_edit.html', cleaner=profile)
# Список клиентов — ТОЛЬКО для роли Admin
@app.route('/admin/clients')
@login_required
@role_required('admin')
def manage_clients():
    clients = User.query.filter_by(role='client').order_by(User.id.asc()).all()
    return render_template('admin_clients.html', clients=clients)

# Редактирование данных клиента — ТОЛЬКО для роли Admin
@app.route('/admin/clients/edit/<int:client_id>', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def edit_client(client_id):
    client = db.session.get(User, client_id)
    if not client or client.role != 'client':
        flash('Клиент не найден.', 'danger')
        return redirect(url_for('manage_clients'))

    if request.method == 'POST':
        new_username = request.form.get('username', '').strip()
        new_phone = request.form.get('phone', '').strip()
        new_password = request.form.get('new_password', '').strip()
        new_role = request.form.get('role', 'client')

        # Проверка уникальности логина, если он изменен
        if new_username != client.username:
            if User.query.filter_by(username=new_username).first():
                flash('Пользователь с таким логином уже существует.', 'danger')
                return redirect(url_for('edit_client', client_id=client.id))
            client.username = new_username

        # Перешифровка номера телефона алгоритмом Fernet
        if new_phone:
            client.phone = new_phone

        # Смена роли (например, при переводе клиента в статус blocked или cleaner)
        if new_role in ('client', 'blocked'):
            client.role = new_role

        # Если введен новый пароль — обновляем Bcrypt-хеш
        if new_password:
            client.password_hash = bcrypt.generate_password_hash(new_password).decode('utf-8')

        db.session.commit()
        log_event(current_user.username, f"Изменены данные клиента #{client.id} ({client.username})", "SUCCESS")
        flash(f'Учетная запись клиента «{client.username}» успешно обновлена!', 'success')
        return redirect(url_for('manage_clients'))

    return render_template('admin_client_edit.html', client=client)

# Удаление клиента (если у него нет заказов в истории) — ТОЛЬКО для роли Admin
@app.route('/admin/clients/delete/<int:client_id>', methods=['POST'])
@login_required
@role_required('admin')
def delete_client(client_id):
    client = db.session.get(User, client_id)
    if not client or client.role != 'client':
        flash('Клиент не найден.', 'danger')
        return redirect(url_for('manage_clients'))

    has_orders = Order.query.filter_by(client_id=client.id).first()
    if has_orders:
        flash(f'Нельзя удалить клиента «{client.username}», так как в базе есть его заказы.', 'warning')
        log_event(current_user.username, f"Отклонено удаление клиента {client.username} (есть связанные заказы)", "WARNING")
        return redirect(url_for('manage_clients'))

    username = client.username
    db.session.delete(client)
    db.session.commit()
    log_event(current_user.username, f"Удалена учетная запись клиента: {username}", "SUCCESS")
    flash(f'Клиент «{username}» удален из системы.', 'success')
    return redirect(url_for('manage_clients'))

if __name__ == '__main__':
    app.run(debug=False)

