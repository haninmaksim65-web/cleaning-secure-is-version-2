import random
from datetime import date, timedelta
from app import app, bcrypt, calculate_cleaning_cost
from models import db, User, CleanerProfile, Order, SecurityLog

def seed():
    with app.app_context():
        db.drop_all()
        db.create_all()

        # 1. Создаем тестовые учетные записи для всех ролей
        admin = User(username='admin', password_hash=bcrypt.generate_password_hash('Admin123!').decode(), role='admin')
        admin.phone = '+79001112233'

        client1 = User(username='client1', password_hash=bcrypt.generate_password_hash('Client123!').decode(), role='client')
        client1.phone = '+79102223344'

        cleaner_u1 = User(username='cleaner1', password_hash=bcrypt.generate_password_hash('Clean123!').decode(), role='cleaner')
        cleaner_u1.phone = '+79203334455'

        cleaner_u2 = User(username='cleaner2', password_hash=bcrypt.generate_password_hash('Clean456!').decode(), role='cleaner')
        cleaner_u2.phone = '+79204445566'

        db.session.add_all([admin, client1, cleaner_u1, cleaner_u2])
        db.session.commit()

        c1 = CleanerProfile(user_id=cleaner_u1.id, full_name='Смирнова Анна Сергеевна', specialization='Генеральная уборка, эко-средства', rating=4.95, completed_orders=1420)
        c2 = CleanerProfile(user_id=cleaner_u2.id, full_name='Волков Дмитрий Игоревич', specialization='Уборка после ремонта, мойка окон', rating=4.85, completed_orders=1180)
        db.session.add_all([c1, c2])
        db.session.commit()

        # 2. Генерация 5200 заказов в таблице orders для аналитики в Yandex DataLens
        streets = ['ул. Ленина', 'ул. Карла Маркса', 'пр-т Победы', 'ул. Радищева', 'ул. Дзержинского', 'пр-т Дериглазова']
        types = ['standard', 'deep', 'post_repair']
        statuses = ['Выполнен', 'Выполнен', 'Выполнен', 'В работе', 'Отменен']
        start_date = date(2026, 1, 1)

        orders_batch = []
        for i in range(5200):
            c_type = random.choice(types)
            area = round(random.uniform(25.0, 140.0), 1)
            win = random.choice([True, False])
            pets = random.choice([True, False])
            sched = start_date + timedelta(days=random.randint(0, 360))
            cost = calculate_cleaning_cost(c_type, area, win, pets)
            status = random.choice(statuses)
            addr = f"г. Курск, {random.choice(streets)}, д. {random.randint(1, 120)}, кв. {random.randint(1, 200)}"

            o = Order(
                client_id=client1.id,
                cleaner_id=random.choice([c1.id, c2.id]),
                cleaning_type=c_type,
                area_sqm=area,
                has_windows=win,
                has_pets=pets,
                scheduled_date=sched,
                total_cost=cost,
                status=status
            )
            o.address = addr
            orders_batch.append(o)

            if len(orders_batch) == 500:
                db.session.bulk_save_objects(orders_batch)
                db.session.commit()
                orders_batch.clear()

        db.session.add(SecurityLog(actor='system', action='Инициализация БД и генерация 5200 записей', status='SUCCESS'))
        db.session.commit()
        print("База данных успешно заполнена (5200+ заказов)!")

if __name__ == '__main__':
    seed()

