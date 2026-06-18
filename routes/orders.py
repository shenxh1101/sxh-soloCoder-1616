from flask import Blueprint, request, jsonify, g, current_app
import sqlite3
from datetime import datetime

orders_bp = Blueprint('orders', __name__, url_prefix='/api/orders')


def get_db():
    if 'db' not in g:
        g.db = sqlite3.connect(current_app.config['DATABASE'])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def generate_order_no():
    now = datetime.now()
    prefix = now.strftime('%Y%m%d%H%M%S')
    import random
    suffix = str(random.randint(1000, 9999))
    return f'ORD{prefix}{suffix}'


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


@orders_bp.route('/grades', methods=['GET'])
def get_grades():
    db = get_db()
    grades = db.execute('SELECT * FROM grades ORDER BY id').fetchall()
    return jsonify([dict(g) for g in grades])


@orders_bp.route('/classes', methods=['GET'])
def get_classes():
    db = get_db()
    grade_id = request.args.get('grade_id', type=int)
    query = 'SELECT * FROM classes'
    params = []
    if grade_id:
        query += ' WHERE grade_id = ?'
        params.append(grade_id)
    query += ' ORDER BY id'
    classes = db.execute(query, params).fetchall()
    return jsonify([dict(c) for c in classes])


@orders_bp.route('/classes', methods=['POST'])
def add_class():
    db = get_db()
    data = request.json
    name = data.get('name', '')
    grade_id = data.get('grade_id')

    if not name or not grade_id:
        return jsonify({'error': '班级名称和年级不能为空'}), 400

    cursor = db.execute(
        'INSERT INTO classes (name, grade_id) VALUES (?, ?)',
        (name, grade_id)
    )
    db.commit()
    new_class = db.execute('SELECT * FROM classes WHERE id = ?', (cursor.lastrowid,)).fetchone()
    return jsonify(dict(new_class)), 201


@orders_bp.route('/discount-rules', methods=['GET'])
def get_discount_rules():
    db = get_db()
    rules = db.execute('SELECT * FROM discount_rules ORDER BY min_amount').fetchall()
    return jsonify([dict(r) for r in rules])


@orders_bp.route('/calculate', methods=['POST'])
def calculate_order():
    db = get_db()
    data = request.json
    items = data.get('items', [])

    if not items:
        return jsonify({'error': '订单项不能为空'}), 400

    total_amount = 0
    result_items = []

    for item in items:
        product = db.execute('SELECT * FROM products WHERE id = ?', (item['product_id'],)).fetchone()
        if not product:
            return jsonify({'error': f'商品ID {item["product_id"]} 不存在'}), 400

        quantity = item['quantity']
        unit_price = product['sell_price']
        subtotal = unit_price * quantity
        total_amount += subtotal

        result_items.append({
            'product_id': product['id'],
            'product_name': product['name'],
            'quantity': quantity,
            'unit_price': unit_price,
            'subtotal': round(subtotal, 2)
        })

    discount_info = calculate_discount(db, total_amount)

    return jsonify({
        'items': result_items,
        'total_amount': round(total_amount, 2),
        'discount_amount': discount_info['discount_amount'],
        'final_amount': discount_info['final_amount'],
        'discount_rate': discount_info['discount_rate'],
        'rule_description': discount_info['rule_description']
    })


@orders_bp.route('', methods=['POST'])
def create_order():
    db = get_db()
    data = request.json

    items = data.get('items', [])
    class_id = data.get('class_id')
    grade_id = data.get('grade_id')
    activity_id = data.get('activity_id')
    order_type = data.get('order_type', 'class')
    remark = data.get('remark', '')

    if not items:
        return jsonify({'error': '订单项不能为空'}), 400

    total_amount = 0
    order_items_data = []
    stock_errors = []

    for item in items:
        product = db.execute('SELECT * FROM products WHERE id = ?', (item['product_id'],)).fetchone()
        if not product:
            return jsonify({'error': f'商品ID {item["product_id"]} 不存在'}), 400

        quantity = item['quantity']
        if quantity <= 0:
            return jsonify({'error': '数量必须大于0'}), 400

        if product['stock'] < quantity:
            stock_errors.append({
                'product_id': product['id'],
                'product_name': product['name'],
                'current_stock': product['stock'],
                'required': quantity,
                'shortage': quantity - product['stock']
            })
            continue

        unit_price = product['sell_price']
        subtotal = unit_price * quantity
        total_amount += subtotal

        order_items_data.append({
            'product_id': product['id'],
            'product_name': product['name'],
            'quantity': quantity,
            'unit_price': unit_price,
            'subtotal': subtotal
        })

    if stock_errors:
        error_msg = '以下商品库存不足：\n'
        for e in stock_errors:
            error_msg += f'• {e["product_name"]}：需要 {e["required"]} 个，现有 {e["current_stock"]} 个，还差 {e["shortage"]} 个\n'
        return jsonify({
            'error': error_msg.strip(),
            'stock_errors': stock_errors
        }), 400

    if not order_items_data:
        return jsonify({'error': '没有有效的订单项'}), 400

    discount_info = calculate_discount(db, total_amount)

    order_no = generate_order_no()

    cursor = db.execute('''
        INSERT INTO orders (order_no, class_id, grade_id, activity_id, total_amount, discount_amount, final_amount, order_type, remark)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (
        order_no,
        class_id,
        grade_id,
        activity_id,
        round(total_amount, 2),
        discount_info['discount_amount'],
        discount_info['final_amount'],
        order_type,
        remark
    ))
    order_id = cursor.lastrowid

    for item in order_items_data:
        db.execute('''
            INSERT INTO order_items (order_id, product_id, quantity, unit_price, subtotal)
            VALUES (?, ?, ?, ?, ?)
        ''', (order_id, item['product_id'], item['quantity'], item['unit_price'], round(item['subtotal'], 2)))

        db.execute(
            'UPDATE products SET stock = stock - ? WHERE id = ?',
            (item['quantity'], item['product_id'])
        )

    db.commit()

    order = db.execute('SELECT * FROM orders WHERE id = ?', (order_id,)).fetchone()
    items_result = db.execute('''
        SELECT oi.*, p.name as product_name
        FROM order_items oi
        LEFT JOIN products p ON oi.product_id = p.id
        WHERE oi.order_id = ?
    ''', (order_id,)).fetchall()

    result = dict(order)
    result['items'] = [dict(item) for item in items_result]

    return jsonify(result), 201


@orders_bp.route('', methods=['GET'])
def get_orders():
    db = get_db()
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    order_type = request.args.get('order_type')
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')

    query = '''
        SELECT o.*, 
               g.name as grade_name,
               c.name as class_name,
               a.name as activity_name
        FROM orders o
        LEFT JOIN grades g ON o.grade_id = g.id
        LEFT JOIN classes c ON o.class_id = c.id
        LEFT JOIN activities a ON o.activity_id = a.id
        WHERE o.voided = 0
    '''
    count_query = 'SELECT COUNT(*) as total FROM orders o WHERE o.voided = 0'
    params = []

    if order_type:
        query += ' AND o.order_type = ?'
        count_query += ' AND o.order_type = ?'
        params.append(order_type)

    if start_date:
        query += ' AND date(o.created_at) >= date(?)'
        count_query += ' AND date(o.created_at) >= date(?)'
        params.append(start_date)

    if end_date:
        query += ' AND date(o.created_at) <= date(?)'
        count_query += ' AND date(o.created_at) <= date(?)'
        params.append(end_date)

    query += ' ORDER BY o.created_at DESC LIMIT ? OFFSET ?'
    params.extend([per_page, (page - 1) * per_page])

    orders = db.execute(query, params).fetchall()
    total = db.execute(count_query, params[:-2]).fetchone()['total']

    return jsonify({
        'orders': [dict(o) for o in orders],
        'total': total,
        'page': page,
        'per_page': per_page
    })


@orders_bp.route('/<int:order_id>/void', methods=['POST'])
def void_order(order_id):
    db = get_db()
    data = request.json
    reason = data.get('reason', '')

    order = db.execute('SELECT * FROM orders WHERE id = ? AND voided = 0', (order_id,)).fetchone()
    if not order:
        return jsonify({'error': '订单不存在或已作废'}), 404

    items = db.execute('''
        SELECT oi.*, p.name as product_name
        FROM order_items oi
        LEFT JOIN products p ON oi.product_id = p.id
        WHERE oi.order_id = ?
    ''', (order_id,)).fetchall()

    for item in items:
        db.execute(
            'UPDATE products SET stock = stock + ? WHERE id = ?',
            (item['quantity'], item['product_id'])
        )

    db.execute('''
        UPDATE orders
        SET voided = 1, voided_at = CURRENT_TIMESTAMP, void_reason = ?
        WHERE id = ?
    ''', (reason, order_id))
    db.commit()

    return jsonify({'message': '已作废，库存已回滚'})


@orders_bp.route('/<int:order_id>', methods=['GET'])
def get_order(order_id):
    db = get_db()
    order = db.execute('''
        SELECT o.*, 
               g.name as grade_name,
               c.name as class_name,
               a.name as activity_name
        FROM orders o
        LEFT JOIN grades g ON o.grade_id = g.id
        LEFT JOIN classes c ON o.class_id = c.id
        LEFT JOIN activities a ON o.activity_id = a.id
        WHERE o.id = ? AND o.voided = 0
    ''', (order_id,)).fetchone()

    if not order:
        return jsonify({'error': '订单不存在或已作废'}), 404

    items = db.execute('''
        SELECT oi.*, p.name as product_name
        FROM order_items oi
        LEFT JOIN products p ON oi.product_id = p.id
        WHERE oi.order_id = ?
    ''', (order_id,)).fetchall()

    result = dict(order)
    result['items'] = [dict(item) for item in items]

    return jsonify(result)
