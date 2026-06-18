from flask import Blueprint, request, jsonify, g, current_app
import sqlite3

activities_bp = Blueprint('activities', __name__, url_prefix='/api/activities')


def get_db():
    if 'db' not in g:
        g.db = sqlite3.connect(current_app.config['DATABASE'])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@activities_bp.route('', methods=['GET'])
def get_activities():
    db = get_db()
    activities = db.execute('SELECT * FROM activities ORDER BY start_date DESC').fetchall()
    return jsonify([dict(a) for a in activities])


@activities_bp.route('/<int:activity_id>', methods=['GET'])
def get_activity(activity_id):
    db = get_db()
    activity = db.execute('SELECT * FROM activities WHERE id = ?', (activity_id,)).fetchone()
    if not activity:
        return jsonify({'error': '活动不存在'}), 404
    return jsonify(dict(activity))


@activities_bp.route('', methods=['POST'])
def create_activity():
    db = get_db()
    data = request.json

    if not data.get('name') or not data.get('start_date') or not data.get('end_date'):
        return jsonify({'error': '活动名称、开始日期和结束日期不能为空'}), 400

    cursor = db.execute('''
        INSERT INTO activities (name, start_date, end_date, description)
        VALUES (?, ?, ?, ?)
    ''', (
        data['name'],
        data['start_date'],
        data['end_date'],
        data.get('description', '')
    ))
    db.commit()

    activity = db.execute('SELECT * FROM activities WHERE id = ?', (cursor.lastrowid,)).fetchone()
    return jsonify(dict(activity)), 201


@activities_bp.route('/<int:activity_id>', methods=['PUT'])
def update_activity(activity_id):
    db = get_db()
    data = request.json

    activity = db.execute('SELECT * FROM activities WHERE id = ?', (activity_id,)).fetchone()
    if not activity:
        return jsonify({'error': '活动不存在'}), 404

    db.execute('''
        UPDATE activities
        SET name = ?, start_date = ?, end_date = ?, description = ?
        WHERE id = ?
    ''', (
        data.get('name', activity['name']),
        data.get('start_date', activity['start_date']),
        data.get('end_date', activity['end_date']),
        data.get('description', activity['description']),
        activity_id
    ))
    db.commit()

    updated = db.execute('SELECT * FROM activities WHERE id = ?', (activity_id,)).fetchone()
    return jsonify(dict(updated))


@activities_bp.route('/<int:activity_id>', methods=['DELETE'])
def delete_activity(activity_id):
    db = get_db()
    activity = db.execute('SELECT * FROM activities WHERE id = ?', (activity_id,)).fetchone()
    if not activity:
        return jsonify({'error': '活动不存在'}), 404

    db.execute('DELETE FROM activities WHERE id = ?', (activity_id,))
    db.commit()

    return jsonify({'message': '删除成功'})


@activities_bp.route('/<int:activity_id>/stats', methods=['GET'])
def get_activity_stats(activity_id):
    db = get_db()
    activity = db.execute('SELECT * FROM activities WHERE id = ?', (activity_id,)).fetchone()
    if not activity:
        return jsonify({'error': '活动不存在'}), 404

    start_date = activity['start_date']
    end_date = activity['end_date']

    order_count = db.execute('''
        SELECT COUNT(*) as count FROM orders 
        WHERE date(created_at) >= date(?) AND date(created_at) <= date(?) AND voided = 0
    ''', (start_date, end_date)).fetchone()['count']

    total_sales = db.execute('''
        SELECT COALESCE(SUM(final_amount), 0) as total FROM orders 
        WHERE date(created_at) >= date(?) AND date(created_at) <= date(?) AND voided = 0
    ''', (start_date, end_date)).fetchone()['total']

    total_items = db.execute('''
        SELECT COALESCE(SUM(oi.quantity), 0) as total
        FROM order_items oi
        JOIN orders o ON oi.order_id = o.id
        WHERE date(o.created_at) >= date(?) AND date(o.created_at) <= date(?) AND o.voided = 0
    ''', (start_date, end_date)).fetchone()['total']

    top_products = db.execute('''
        SELECT p.id, p.name, SUM(oi.quantity) as total_quantity, SUM(oi.subtotal) as total_sales
        FROM order_items oi
        JOIN products p ON oi.product_id = p.id
        JOIN orders o ON oi.order_id = o.id
        WHERE date(o.created_at) >= date(?) AND date(o.created_at) <= date(?) AND o.voided = 0
        GROUP BY p.id, p.name
        ORDER BY total_quantity DESC
        LIMIT 10
    ''', (start_date, end_date)).fetchall()

    return jsonify({
        'activity': dict(activity),
        'order_count': order_count,
        'total_sales': round(total_sales, 2),
        'total_items': total_items,
        'top_products': [dict(p) for p in top_products],
        'date_range': {'start': start_date, 'end': end_date}
    })
