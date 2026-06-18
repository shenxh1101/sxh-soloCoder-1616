import os
import sqlite3
from datetime import datetime
from flask import g

DATABASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'stationery.db')


def get_db(app=None):
    if 'db' not in g:
        g.db = sqlite3.connect(app.config['DATABASE'] if app else DATABASE)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(exception=None):
    db = g.pop('db', None)
    if db is not None:
        db.close()


def init_db():
    db = sqlite3.connect(DATABASE)
    db.execute("PRAGMA foreign_keys = ON")
    cursor = db.cursor()

    cursor.executescript('''
        CREATE TABLE IF NOT EXISTS categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE
        );

        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            category_id INTEGER NOT NULL,
            stock INTEGER NOT NULL DEFAULT 0,
            cost_price REAL NOT NULL DEFAULT 0,
            sell_price REAL NOT NULL DEFAULT 0,
            warning_threshold INTEGER NOT NULL DEFAULT 10,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (category_id) REFERENCES categories(id)
        );

        CREATE TABLE IF NOT EXISTS grades (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE
        );

        CREATE TABLE IF NOT EXISTS classes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            grade_id INTEGER NOT NULL,
            FOREIGN KEY (grade_id) REFERENCES grades(id)
        );

        CREATE TABLE IF NOT EXISTS activities (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL,
            description TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS discount_rules (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            min_amount REAL NOT NULL,
            discount_rate REAL NOT NULL,
            description TEXT
        );

        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_no TEXT NOT NULL UNIQUE,
            class_id INTEGER,
            grade_id INTEGER,
            activity_id INTEGER,
            total_amount REAL NOT NULL DEFAULT 0,
            discount_amount REAL NOT NULL DEFAULT 0,
            final_amount REAL NOT NULL DEFAULT 0,
            order_type TEXT NOT NULL DEFAULT 'class',
            remark TEXT,
            voided INTEGER NOT NULL DEFAULT 0,
            voided_at TIMESTAMP,
            void_reason TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (class_id) REFERENCES classes(id),
            FOREIGN KEY (grade_id) REFERENCES grades(id),
            FOREIGN KEY (activity_id) REFERENCES activities(id)
        );

        CREATE TABLE IF NOT EXISTS order_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL,
            quantity INTEGER NOT NULL,
            unit_price REAL NOT NULL,
            subtotal REAL NOT NULL,
            FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE CASCADE,
            FOREIGN KEY (product_id) REFERENCES products(id)
        );

        CREATE TABLE IF NOT EXISTS stock_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER NOT NULL,
            supplier_id INTEGER,
            quantity INTEGER NOT NULL,
            unit_cost REAL NOT NULL DEFAULT 0,
            total_cost REAL NOT NULL DEFAULT 0,
            remark TEXT,
            voided INTEGER NOT NULL DEFAULT 0,
            voided_at TIMESTAMP,
            void_reason TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (product_id) REFERENCES products(id),
            FOREIGN KEY (supplier_id) REFERENCES suppliers(id)
        );

        CREATE TABLE IF NOT EXISTS suppliers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            contact TEXT,
            phone TEXT,
            address TEXT,
            remark TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS stock_takes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            take_no TEXT NOT NULL UNIQUE,
            total_items INTEGER NOT NULL DEFAULT 0,
            total_diff INTEGER NOT NULL DEFAULT 0,
            total_profit_loss REAL NOT NULL DEFAULT 0,
            remark TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS stock_take_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            take_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL,
            system_stock INTEGER NOT NULL,
            actual_stock INTEGER NOT NULL,
            diff INTEGER NOT NULL,
            unit_cost REAL NOT NULL DEFAULT 0,
            profit_loss REAL NOT NULL DEFAULT 0,
            remark TEXT,
            FOREIGN KEY (take_id) REFERENCES stock_takes(id) ON DELETE CASCADE,
            FOREIGN KEY (product_id) REFERENCES products(id)
        );
    ''')

    try:
        cursor.execute("ALTER TABLE stock_records ADD COLUMN supplier_id INTEGER REFERENCES suppliers(id)")
    except sqlite3.OperationalError:
        pass

    try:
        cursor.execute("ALTER TABLE orders ADD COLUMN voided INTEGER NOT NULL DEFAULT 0")
    except sqlite3.OperationalError:
        pass
    try:
        cursor.execute("ALTER TABLE orders ADD COLUMN voided_at TIMESTAMP")
    except sqlite3.OperationalError:
        pass
    try:
        cursor.execute("ALTER TABLE orders ADD COLUMN void_reason TEXT")
    except sqlite3.OperationalError:
        pass

    try:
        cursor.execute("ALTER TABLE stock_records ADD COLUMN voided INTEGER NOT NULL DEFAULT 0")
    except sqlite3.OperationalError:
        pass
    try:
        cursor.execute("ALTER TABLE stock_records ADD COLUMN voided_at TIMESTAMP")
    except sqlite3.OperationalError:
        pass
    try:
        cursor.execute("ALTER TABLE stock_records ADD COLUMN void_reason TEXT")
    except sqlite3.OperationalError:
        pass

    categories = ['笔', '本子', '书包', '美术用品', '办公耗材']
    for cat in categories:
        cursor.execute('INSERT OR IGNORE INTO categories (name) VALUES (?)', (cat,))

    grades = ['一年级', '二年级', '三年级', '四年级', '五年级', '六年级', '初一', '初二', '初三', '高一', '高二', '高三']
    for grade in grades:
        cursor.execute('INSERT OR IGNORE INTO grades (name) VALUES (?)', (grade,))

    cursor.execute('SELECT COUNT(*) FROM suppliers')
    if cursor.fetchone()[0] == 0:
        suppliers = [
            ('晨光文具总代理', '张经理', '13800138001', '批发市场A区15号', '主营笔、本子'),
            ('得力办公耗材', '李总', '13900139002', '办公用品城B座', '办公耗材、书包'),
            ('美术用品批发', '王姐', '13700137003', '文化用品市场3楼', '美术用品'),
        ]
        for sup in suppliers:
            cursor.execute(
                'INSERT INTO suppliers (name, contact, phone, address, remark) VALUES (?, ?, ?, ?, ?)',
                sup
            )

    cursor.execute('SELECT COUNT(*) FROM discount_rules')
    if cursor.fetchone()[0] == 0:
        discount_rules = [
            (100, 0.95, '满100打95折'),
            (200, 0.90, '满200打9折'),
            (500, 0.85, '满500打85折'),
            (1000, 0.80, '满1000打8折'),
        ]
        for rule in discount_rules:
            cursor.execute(
                'INSERT INTO discount_rules (min_amount, discount_rate, description) VALUES (?, ?, ?)',
                rule
            )

    db.commit()
    db.close()


def generate_order_no():
    now = datetime.now()
    prefix = now.strftime('%Y%m%d%H%M%S')
    import random
    suffix = str(random.randint(1000, 9999))
    return f'ORD{prefix}{suffix}'


def generate_take_no():
    now = datetime.now()
    prefix = now.strftime('%Y%m%d%H%M%S')
    import random
    suffix = str(random.randint(100, 999))
    return f'TAKE{prefix}{suffix}'


def calculate_discount(db, total_amount):
    rules = db.execute(
        'SELECT * FROM discount_rules WHERE min_amount <= ? ORDER BY min_amount DESC LIMIT 1',
        (total_amount,)
    ).fetchall()
    if rules:
        rule = rules[0]
        discount_rate = rule['discount_rate']
        discount_amount = total_amount * (1 - discount_rate)
        final_amount = total_amount - discount_amount
        return {
            'discount_rate': discount_rate,
            'discount_amount': round(discount_amount, 2),
            'final_amount': round(final_amount, 2),
            'rule_description': rule['description']
        }
    return {
        'discount_rate': 1.0,
        'discount_amount': 0,
        'final_amount': total_amount,
        'rule_description': '无折扣'
    }
