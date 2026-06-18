from flask import Blueprint, request, jsonify, g, current_app
import sqlite3

stats_bp = Blueprint('stats', __name__, url_prefix='/api/stats')


def get_db():
    if 'db' not in g:
        g.db = sqlite3.connect(current_app.config['DATABASE'])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@stats_bp.route('/overview', methods=['GET'])
def get_overview():
    db = get_db()

    today_orders = db.execute('''
        SELECT COUNT(*) as count, COALESCE(SUM(final_amount), 0) as sales
        FROM orders WHERE date(created_at) = date('now')
    ''').fetchone()

    total_products = db.execute('SELECT COUNT(*) as count FROM products').fetchone()['count']
    total_categories = db.execute('SELECT COUNT(*) as count FROM categories').fetchone()['count']
    low_stock_count = db.execute('''
        SELECT COUNT(*) as count FROM products WHERE stock <= warning_threshold
    ''').fetchone()['count']

    total_orders = db.execute('SELECT COUNT(*) as count FROM orders').fetchone()['count']
    total_sales = db.execute('SELECT COALESCE(SUM(final_amount), 0) as total FROM orders').fetchone()['total']

    return jsonify({
        'today_orders': today_orders['count'],
        'today_sales': round(today_orders['sales'], 2),
        'total_products': total_products,
        'total_categories': total_categories,
        'low_stock_count': low_stock_count,
        'total_orders': total_orders,
        'total_sales': round(total_sales, 2)
    })


@stats_bp.route('/top-products', methods=['GET'])
def get_top_products():
    db = get_db()
    limit = request.args.get('limit', 10, type=int)
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')
    category_id = request.args.get('category_id', type=int)

    query = '''
        SELECT p.id, p.name, c.name as category_name,
               COALESCE(SUM(oi.quantity), 0) as total_quantity,
               COALESCE(SUM(oi.subtotal), 0) as total_sales
        FROM products p
        JOIN categories c ON p.category_id = c.id
        LEFT JOIN order_items oi ON p.id = oi.product_id
        LEFT JOIN orders o ON oi.order_id = o.id
        WHERE 1=1
    '''
    params = []

    if start_date:
        query += ' AND (o.id IS NULL OR date(o.created_at) >= date(?))'
        params.append(start_date)

    if end_date:
        query += ' AND (o.id IS NULL OR date(o.created_at) <= date(?))'
        params.append(end_date)

    if category_id:
        query += ' AND p.category_id = ?'
        params.append(category_id)

    query += ' GROUP BY p.id, p.name, c.name ORDER BY total_quantity DESC LIMIT ?'
    params.append(limit)

    products = db.execute(query, params).fetchall()
    return jsonify([dict(p) for p in products])


@stats_bp.route('/by-grade', methods=['GET'])
def get_stats_by_grade():
    db = get_db()
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')

    query = '''
        SELECT g.id, g.name,
               COUNT(DISTINCT o.id) as order_count,
               COALESCE(SUM(oi.quantity), 0) as total_quantity,
               COALESCE(SUM(o.final_amount), 0) as total_sales
        FROM grades g
        LEFT JOIN orders o ON g.id = o.grade_id
        LEFT JOIN order_items oi ON o.id = oi.order_id
        WHERE 1=1
    '''
    params = []

    if start_date:
        query += ' AND (o.id IS NULL OR date(o.created_at) >= date(?))'
        params.append(start_date)

    if end_date:
        query += ' AND (o.id IS NULL OR date(o.created_at) <= date(?))'
        params.append(end_date)

    query += ' GROUP BY g.id, g.name ORDER BY total_sales DESC'

    grades = db.execute(query, params).fetchall()
    return jsonify([dict(g) for g in grades])


@stats_bp.route('/by-category', methods=['GET'])
def get_stats_by_category():
    db = get_db()
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')

    query = '''
        SELECT c.id, c.name,
               COALESCE(SUM(oi.quantity), 0) as total_quantity,
               COALESCE(SUM(oi.subtotal), 0) as total_sales
        FROM categories c
        LEFT JOIN products p ON c.id = p.category_id
        LEFT JOIN order_items oi ON p.id = oi.product_id
        LEFT JOIN orders o ON oi.order_id = o.id
        WHERE 1=1
    '''
    params = []

    if start_date:
        query += ' AND (o.id IS NULL OR date(o.created_at) >= date(?))'
        params.append(start_date)

    if end_date:
        query += ' AND (o.id IS NULL OR date(o.created_at) <= date(?))'
        params.append(end_date)

    query += ' GROUP BY c.id, c.name ORDER BY total_sales DESC'

    categories = db.execute(query, params).fetchall()
    return jsonify([dict(c) for c in categories])


@stats_bp.route('/sales-trend', methods=['GET'])
def get_sales_trend():
    db = get_db()
    days = request.args.get('days', 7, type=int)

    trend = db.execute('''
        SELECT date(created_at) as date,
               COUNT(*) as order_count,
               COALESCE(SUM(final_amount), 0) as total_sales
        FROM orders
        WHERE date(created_at) >= date('now', '-' || ? || ' days')
        GROUP BY date(created_at)
        ORDER BY date ASC
    ''', (days,)).fetchall()

    return jsonify([dict(t) for t in trend])
