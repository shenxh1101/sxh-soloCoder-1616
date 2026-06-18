from flask import Blueprint, request, jsonify, g, current_app
import sqlite3
from database import generate_take_no

inventory_bp = Blueprint('inventory', __name__, url_prefix='/api/inventory')


def get_db():
    if 'db' not in g:
        g.db = sqlite3.connect(current_app.config['DATABASE'])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@inventory_bp.route('/stock-takes', methods=['GET'])
def get_stock_takes():
    db = get_db()
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')

    query = 'SELECT * FROM stock_takes WHERE 1=1'
    count_query = 'SELECT COUNT(*) as total FROM stock_takes WHERE 1=1'
    params = []

    if start_date:
        query += ' AND date(created_at) >= date(?)'
        count_query += ' AND date(created_at) >= date(?)'
        params.append(start_date)
    if end_date:
        query += ' AND date(created_at) <= date(?)'
        count_query += ' AND date(created_at) <= date(?)'
        params.append(end_date)

    query += ' ORDER BY created_at DESC LIMIT ? OFFSET ?'
    params.extend([per_page, (page - 1) * per_page])

    takes = db.execute(query, params).fetchall()
    total = db.execute(count_query, params[:-2]).fetchone()['total']

    return jsonify({
        'takes': [dict(t) for t in takes],
        'total': total,
        'page': page,
        'per_page': per_page
    })


@inventory_bp.route('/stock-takes/<int:take_id>', methods=['GET'])
def get_stock_take(take_id):
    db = get_db()
    take = db.execute('SELECT * FROM stock_takes WHERE id = ?', (take_id,)).fetchone()
    if not take:
        return jsonify({'error': '盘点记录不存在'}), 404

    items = db.execute('''
        SELECT sti.*, p.name as product_name, c.name as category_name
        FROM stock_take_items sti
        LEFT JOIN products p ON sti.product_id = p.id
        LEFT JOIN categories c ON p.category_id = c.id
        WHERE sti.take_id = ?
        ORDER BY p.category_id, p.name
    ''', (take_id,)).fetchall()

    result = dict(take)
    result['items'] = [dict(i) for i in items]
    return jsonify(result)


@inventory_bp.route('/stock-takes', methods=['POST'])
def create_stock_take():
    db = get_db()
    data = request.json
    items = data.get('items', [])
    remark = data.get('remark', '')

    if not items:
        return jsonify({'error': '请录入盘点商品'}), 400

    take_no = generate_take_no()
    total_items = len(items)
    total_diff = 0
    total_profit_loss = 0

    take_items_data = []
    for item in items:
        product = db.execute('SELECT * FROM products WHERE id = ?', (item['product_id'],)).fetchone()
        if not product:
            continue

        system_stock = product['stock']
        actual_stock = int(item.get('actual_stock', system_stock))
        diff = actual_stock - system_stock
        unit_cost = product['cost_price']
        profit_loss = round(diff * unit_cost, 2)

        total_diff += diff
        total_profit_loss += profit_loss

        take_items_data.append({
            'product_id': product['id'],
            'system_stock': system_stock,
            'actual_stock': actual_stock,
            'diff': diff,
            'unit_cost': unit_cost,
            'profit_loss': profit_loss,
            'remark': item.get('remark', '')
        })

        db.execute(
            'UPDATE products SET stock = ? WHERE id = ?',
            (actual_stock, product['id'])
        )

    cursor = db.execute('''
        INSERT INTO stock_takes (take_no, total_items, total_diff, total_profit_loss, remark)
        VALUES (?, ?, ?, ?, ?)
    ''', (take_no, total_items, total_diff, round(total_profit_loss, 2), remark))
    take_id = cursor.lastrowid

    for ti in take_items_data:
        db.execute('''
            INSERT INTO stock_take_items (take_id, product_id, system_stock, actual_stock, diff, unit_cost, profit_loss, remark)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            take_id, ti['product_id'], ti['system_stock'], ti['actual_stock'],
            ti['diff'], ti['unit_cost'], ti['profit_loss'], ti['remark']
        ))

    db.commit()

    result = db.execute('SELECT * FROM stock_takes WHERE id = ?', (take_id,)).fetchone()
    return jsonify(dict(result)), 201


@inventory_bp.route('/stock-takes/<int:take_id>', methods=['DELETE'])
def delete_stock_take(take_id):
    db = get_db()
    take = db.execute('SELECT * FROM stock_takes WHERE id = ?', (take_id,)).fetchone()
    if not take:
        return jsonify({'error': '盘点记录不存在'}), 404

    items = db.execute('SELECT * FROM stock_take_items WHERE take_id = ?', (take_id,)).fetchall()
    for item in items:
        db.execute(
            'UPDATE products SET stock = stock - ? WHERE id = ?',
            (item['diff'], item['product_id'])
        )

    db.execute('DELETE FROM stock_takes WHERE id = ?', (take_id,))
    db.commit()
    return jsonify({'message': '删除成功，库存已回滚'})
