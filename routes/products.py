from flask import Blueprint, request, jsonify, g, current_app
import sqlite3
import os

products_bp = Blueprint('products', __name__, url_prefix='/api/products')


def get_db():
    if 'db' not in g:
        g.db = sqlite3.connect(current_app.config['DATABASE'])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@products_bp.route('/categories', methods=['GET'])
def get_categories():
    db = get_db()
    categories = db.execute('SELECT * FROM categories ORDER BY id').fetchall()
    return jsonify([dict(cat) for cat in categories])


@products_bp.route('', methods=['GET'])
def get_products():
    db = get_db()
    category_id = request.args.get('category_id', type=int)
    keyword = request.args.get('keyword', '')
    low_stock = request.args.get('low_stock', 'false') == 'true'

    query = '''
        SELECT p.*, c.name as category_name
        FROM products p
        LEFT JOIN categories c ON p.category_id = c.id
        WHERE 1=1
    '''
    params = []

    if category_id:
        query += ' AND p.category_id = ?'
        params.append(category_id)

    if keyword:
        query += ' AND p.name LIKE ?'
        params.append(f'%{keyword}%')

    if low_stock:
        query += ' AND p.stock <= p.warning_threshold'

    query += ' ORDER BY p.created_at DESC'

    products = db.execute(query, params).fetchall()
    return jsonify([dict(p) for p in products])


@products_bp.route('/<int:product_id>', methods=['GET'])
def get_product(product_id):
    db = get_db()
    product = db.execute('''
        SELECT p.*, c.name as category_name
        FROM products p
        LEFT JOIN categories c ON p.category_id = c.id
        WHERE p.id = ?
    ''', (product_id,)).fetchone()
    if not product:
        return jsonify({'error': '商品不存在'}), 404
    return jsonify(dict(product))


@products_bp.route('', methods=['POST'])
def create_product():
    db = get_db()
    data = request.json

    if not data.get('name') or not data.get('category_id'):
        return jsonify({'error': '商品名称和分类不能为空'}), 400

    cursor = db.execute('''
        INSERT INTO products (name, category_id, stock, cost_price, sell_price, warning_threshold)
        VALUES (?, ?, ?, ?, ?, ?)
    ''', (
        data['name'],
        data['category_id'],
        data.get('stock', 0),
        data.get('cost_price', 0),
        data.get('sell_price', 0),
        data.get('warning_threshold', 10)
    ))
    db.commit()

    product = db.execute('''
        SELECT p.*, c.name as category_name
        FROM products p
        LEFT JOIN categories c ON p.category_id = c.id
        WHERE p.id = ?
    ''', (cursor.lastrowid,)).fetchone()

    return jsonify(dict(product)), 201


@products_bp.route('/<int:product_id>', methods=['PUT'])
def update_product(product_id):
    db = get_db()
    data = request.json

    product = db.execute('SELECT * FROM products WHERE id = ?', (product_id,)).fetchone()
    if not product:
        return jsonify({'error': '商品不存在'}), 404

    db.execute('''
        UPDATE products
        SET name = ?, category_id = ?, stock = ?, cost_price = ?, sell_price = ?, warning_threshold = ?
        WHERE id = ?
    ''', (
        data.get('name', product['name']),
        data.get('category_id', product['category_id']),
        data.get('stock', product['stock']),
        data.get('cost_price', product['cost_price']),
        data.get('sell_price', product['sell_price']),
        data.get('warning_threshold', product['warning_threshold']),
        product_id
    ))
    db.commit()

    updated = db.execute('''
        SELECT p.*, c.name as category_name
        FROM products p
        LEFT JOIN categories c ON p.category_id = c.id
        WHERE p.id = ?
    ''', (product_id,)).fetchone()

    return jsonify(dict(updated))


@products_bp.route('/<int:product_id>', methods=['DELETE'])
def delete_product(product_id):
    db = get_db()
    product = db.execute('SELECT * FROM products WHERE id = ?', (product_id,)).fetchone()
    if not product:
        return jsonify({'error': '商品不存在'}), 404

    db.execute('DELETE FROM products WHERE id = ?', (product_id,))
    db.commit()

    return jsonify({'message': '删除成功'})


@products_bp.route('/low-stock/count', methods=['GET'])
def get_low_stock_count():
    db = get_db()
    result = db.execute('''
        SELECT COUNT(*) as count
        FROM products
        WHERE stock <= warning_threshold
    ''').fetchone()
    return jsonify({'count': result['count']})


@products_bp.route('/restock-suggestions', methods=['GET'])
def get_restock_suggestions():
    db = get_db()
    days = request.args.get('days', 30, type=int)

    products = db.execute('''
        SELECT p.id, p.name, p.stock, p.cost_price, p.sell_price, p.warning_threshold,
               c.name as category_name,
               COALESCE((
                   SELECT SUM(oi.quantity)
                   FROM order_items oi
                   JOIN orders o ON oi.order_id = o.id
                   WHERE oi.product_id = p.id AND o.voided = 0
                     AND date(o.created_at) >= date('now', '-' || ? || ' days')
               ), 0) as recent_sales
        FROM products p
        LEFT JOIN categories c ON p.category_id = c.id
        WHERE p.stock <= p.warning_threshold
        ORDER BY recent_sales DESC, p.stock ASC
    ''', (days,)).fetchall()

    result = []
    for p in products:
        daily_rate = p['recent_sales'] / days if days > 0 else 0
        suggested = max(p['warning_threshold'] * 2 - p['stock'], int(daily_rate * 14))
        suggested = max(suggested, 1)

        last_supplier = db.execute('''
            SELECT s.id, s.name
            FROM stock_records sr
            LEFT JOIN suppliers s ON sr.supplier_id = s.id
            WHERE sr.product_id = ? AND sr.voided = 0
            ORDER BY sr.created_at DESC LIMIT 1
        ''', (p['id'],)).fetchone()

        result.append({
            'id': p['id'],
            'name': p['name'],
            'category_name': p['category_name'],
            'stock': p['stock'],
            'warning_threshold': p['warning_threshold'],
            'recent_sales': p['recent_sales'],
            'daily_rate': round(daily_rate, 2),
            'suggested_quantity': suggested,
            'cost_price': p['cost_price'],
            'suggested_cost': round(suggested * p['cost_price'], 2),
            'last_supplier_id': last_supplier['id'] if last_supplier else None,
            'last_supplier_name': last_supplier['name'] if last_supplier else None
        })

    return jsonify(result)


@products_bp.route('/<int:product_id>/restock', methods=['POST'])
def restock_product(product_id):
    db = get_db()
    data = request.json

    product = db.execute('SELECT * FROM products WHERE id = ?', (product_id,)).fetchone()
    if not product:
        return jsonify({'error': '商品不存在'}), 404

    quantity = data.get('quantity', 0)
    unit_cost = data.get('unit_cost')
    supplier_id = data.get('supplier_id')
    remark = data.get('remark', '')

    if quantity <= 0:
        return jsonify({'error': '补货数量必须大于 0'}), 400

    if unit_cost is None or unit_cost == '' or (isinstance(unit_cost, (int, float)) and unit_cost < 0):
        return jsonify({'error': '请填写有效的进货单价（不能小于 0）'}), 400

    try:
        unit_cost = float(unit_cost)
    except (ValueError, TypeError):
        return jsonify({'error': '进货单价必须是数字'}), 400

    if unit_cost < 0:
        return jsonify({'error': '进货单价不能为负数'}), 400

    if supplier_id is not None:
        supplier = db.execute('SELECT id FROM suppliers WHERE id = ?', (supplier_id,)).fetchone()
        if not supplier:
            return jsonify({'error': '供应商不存在'}), 400

    total_cost = quantity * unit_cost

    db.execute(
        'UPDATE products SET stock = stock + ?, cost_price = ? WHERE id = ?',
        (quantity, unit_cost, product_id)
    )

    cursor = db.execute('''
        INSERT INTO stock_records (product_id, supplier_id, quantity, unit_cost, total_cost, remark)
        VALUES (?, ?, ?, ?, ?, ?)
    ''', (product_id, supplier_id, quantity, unit_cost, round(total_cost, 2), remark))
    db.commit()

    record = db.execute('SELECT * FROM stock_records WHERE id = ?', (cursor.lastrowid,)).fetchone()
    updated_product = db.execute('''
        SELECT p.*, c.name as category_name
        FROM products p
        LEFT JOIN categories c ON p.category_id = c.id
        WHERE p.id = ?
    ''', (product_id,)).fetchone()

    return jsonify({
        'record': dict(record),
        'product': dict(updated_product)
    }), 201


@products_bp.route('/restock/<int:record_id>/void', methods=['POST'])
def void_restock(record_id):
    db = get_db()
    data = request.json
    reason = data.get('reason', '')

    record = db.execute('''
        SELECT * FROM stock_records WHERE id = ? AND voided = 0
    ''', (record_id,)).fetchone()
    if not record:
        return jsonify({'error': '补货记录不存在或已作废'}), 404

    product = db.execute('SELECT * FROM products WHERE id = ?', (record['product_id'],)).fetchone()
    if not product:
        return jsonify({'error': '商品不存在'}), 404

    if product['stock'] < record['quantity']:
        return jsonify({'error': f'库存不足，当前库存 {product["stock"]}，需要回滚 {record["quantity"]}'}), 400

    db.execute('UPDATE products SET stock = stock - ? WHERE id = ?',
               (record['quantity'], record['product_id']))
    db.execute('''
        UPDATE stock_records
        SET voided = 1, voided_at = CURRENT_TIMESTAMP, void_reason = ?
        WHERE id = ?
    ''', (reason, record_id))
    db.commit()

    return jsonify({'message': '已作废，库存已回滚'})


@products_bp.route('/<int:product_id>/stock-records', methods=['GET'])
def get_stock_records(product_id):
    db = get_db()
    product = db.execute('SELECT * FROM products WHERE id = ?', (product_id,)).fetchone()
    if not product:
        return jsonify({'error': '商品不存在'}), 404

    records = db.execute('''
        SELECT sr.*, s.name as supplier_name
        FROM stock_records sr
        LEFT JOIN suppliers s ON sr.supplier_id = s.id
        WHERE sr.product_id = ? AND sr.voided = 0
        ORDER BY sr.created_at DESC
        LIMIT 20
    ''', (product_id,)).fetchall()

    return jsonify([dict(r) for r in records])
