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

    where_orders = 'WHERE 1=1'
    params_o = []
    if start_date:
        where_orders += ' AND date(created_at) >= date(?)'
        params_o.append(start_date)
    if end_date:
        where_orders += ' AND date(created_at) <= date(?)'
        params_o.append(end_date)

    grades = db.execute('SELECT * FROM grades ORDER BY id').fetchall()
    result = []
    for g in grades:
        params_o_g = [g['id']] + params_o[:]
        order_stats = db.execute(f'''
            SELECT COUNT(*) as order_count,
                   COALESCE(SUM(final_amount), 0) as total_sales
            FROM orders
            WHERE grade_id = ?
            {where_orders.replace('WHERE 1=1 AND', 'AND') if 'WHERE 1=1 AND' in where_orders else (where_orders.replace('WHERE 1=1', '') if where_orders == 'WHERE 1=1' else where_orders.replace('WHERE', 'AND'))}
        ''', params_o_g).fetchone()

        params_q_g = [g['id']] + params_o[:]
        qty = db.execute(f'''
            SELECT COALESCE(SUM(oi.quantity), 0) as total_quantity
            FROM order_items oi
            JOIN orders o ON oi.order_id = o.id
            WHERE o.grade_id = ?
            {where_orders.replace('WHERE 1=1 AND', 'AND') if 'WHERE 1=1 AND' in where_orders else (where_orders.replace('WHERE 1=1', '') if where_orders == 'WHERE 1=1' else where_orders.replace('WHERE', 'AND'))}
        ''', params_q_g).fetchone()

        result.append({
            'id': g['id'],
            'name': g['name'],
            'order_count': order_stats['order_count'],
            'total_quantity': qty['total_quantity'],
            'total_sales': round(order_stats['total_sales'], 2)
        })

    result.sort(key=lambda x: x['total_sales'], reverse=True)
    return jsonify(result)


@stats_bp.route('/by-grade/<int:grade_id>/classes', methods=['GET'])
def get_stats_by_grade_classes(grade_id):
    db = get_db()
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')

    where_sql = 'WHERE o.grade_id = ?'
    params = [grade_id]
    if start_date:
        where_sql += ' AND date(o.created_at) >= date(?)'
        params.append(start_date)
    if end_date:
        where_sql += ' AND date(o.created_at) <= date(?)'
        params.append(end_date)

    query = f'''
        SELECT c.id, c.name, c.grade_id,
               COALESCE(o_stats.order_count, 0) as order_count,
               COALESCE(o_stats.total_sales, 0) as total_sales
        FROM classes c
        LEFT JOIN (
            SELECT o.class_id,
                   COUNT(DISTINCT o.id) as order_count,
                   SUM(o.final_amount) as total_sales
            FROM orders o
            {where_sql}
            GROUP BY o.class_id
        ) o_stats ON c.id = o_stats.class_id
        WHERE c.grade_id = ?
        ORDER BY COALESCE(o_stats.total_sales, 0) DESC
    '''
    all_params = params[:]
    all_params.append(grade_id)

    classes = db.execute(query, all_params).fetchall()
    return jsonify([dict(c) for c in classes])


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


@stats_bp.route('/profit/by-category', methods=['GET'])
def get_profit_by_category():
    db = get_db()
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')

    where_o = 'WHERE 1=1'
    params = []
    if start_date:
        where_o += ' AND date(o.created_at) >= date(?)'
        params.append(start_date)
    if end_date:
        where_o += ' AND date(o.created_at) <= date(?)'
        params.append(end_date)

    query = f'''
        SELECT c.id, c.name,
               COALESCE(SUM(oi.quantity), 0) as total_quantity,
               COALESCE(SUM(oi.subtotal), 0) as total_sales,
               COALESCE(SUM(oi.quantity * p.cost_price), 0) as total_cost,
               COALESCE(SUM(
                   oi.subtotal - oi.quantity * p.cost_price
                   - CASE WHEN o.total_amount > 0
                          THEN (oi.subtotal / o.total_amount) * o.discount_amount
                          ELSE 0 END
               ), 0) as total_profit
        FROM categories c
        LEFT JOIN products p ON c.id = p.category_id
        LEFT JOIN order_items oi ON p.id = oi.product_id
        LEFT JOIN orders o ON oi.order_id = o.id
        {where_o.replace('WHERE 1=1 AND', 'AND').replace('WHERE 1=1', '') if where_o != 'WHERE 1=1' else ''}
        GROUP BY c.id, c.name
        ORDER BY total_profit DESC
    '''

    categories = db.execute(query, params).fetchall()
    result = []
    for c in categories:
        sales = c['total_sales'] or 0
        profit = c['total_profit'] or 0
        margin = round((profit / sales * 100), 2) if sales > 0 else 0
        result.append({
            'id': c['id'],
            'name': c['name'],
            'total_quantity': c['total_quantity'],
            'total_sales': round(sales, 2),
            'total_cost': round(c['total_cost'] or 0, 2),
            'total_profit': round(profit, 2),
            'profit_margin': margin
        })
    return jsonify(result)


@stats_bp.route('/profit/by-grade', methods=['GET'])
def get_profit_by_grade():
    db = get_db()
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')

    where_o = 'WHERE 1=1'
    params = []
    if start_date:
        where_o += ' AND date(o.created_at) >= date(?)'
        params.append(start_date)
    if end_date:
        where_o += ' AND date(o.created_at) <= date(?)'
        params.append(end_date)

    grades = db.execute('SELECT * FROM grades ORDER BY id').fetchall()
    result = []
    for g in grades:
        g_params = [g['id']] + params[:]
        where_clause = f'WHERE o.grade_id = ?'
        if params:
            where_clause += ' ' + where_o.replace('WHERE 1=1 AND', 'AND').replace('WHERE 1=1', '')
        profit_data = db.execute(f'''
            SELECT
                COUNT(DISTINCT o.id) as order_count,
                COALESCE(SUM(o.final_amount), 0) as total_sales,
                COALESCE(SUM(oi.quantity * p.cost_price), 0) as total_cost,
                COALESCE(SUM(
                    oi.subtotal - oi.quantity * p.cost_price
                    - CASE WHEN o.total_amount > 0
                           THEN (oi.subtotal / o.total_amount) * o.discount_amount
                           ELSE 0 END
                ), 0) as total_profit
            FROM orders o
            LEFT JOIN order_items oi ON o.id = oi.order_id
            LEFT JOIN products p ON oi.product_id = p.id
            {where_clause}
        ''', g_params).fetchone()

        sales = profit_data['total_sales'] or 0
        profit = profit_data['total_profit'] or 0
        margin = round((profit / sales * 100), 2) if sales > 0 else 0
        result.append({
            'id': g['id'],
            'name': g['name'],
            'order_count': profit_data['order_count'],
            'total_sales': round(sales, 2),
            'total_cost': round(profit_data['total_cost'] or 0, 2),
            'total_profit': round(profit, 2),
            'profit_margin': margin
        })

    result.sort(key=lambda x: x['total_profit'], reverse=True)
    return jsonify(result)


import csv
from io import StringIO
from flask import Response


def _make_csv_response(header, rows, filename):
    si = StringIO()
    cw = csv.writer(si)
    cw.writerow(header)
    cw.writerows(rows)
    output = si.getvalue()
    return Response(
        '\ufeff' + output,
        mimetype='text/csv; charset=utf-8',
        headers={'Content-Disposition': f'attachment; filename="{filename}"'}
    )


@stats_bp.route('/export/orders', methods=['GET'])
def export_orders():
    db = get_db()
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')

    query = '''
        SELECT o.order_no, o.created_at, g.name as grade_name, c.name as class_name,
               a.name as activity_name, o.total_amount, o.discount_amount, o.final_amount,
               p.name as product_name, oi.quantity, oi.unit_price, oi.subtotal, o.remark
        FROM orders o
        LEFT JOIN grades g ON o.grade_id = g.id
        LEFT JOIN classes c ON o.class_id = c.id
        LEFT JOIN activities a ON o.activity_id = a.id
        LEFT JOIN order_items oi ON o.id = oi.order_id
        LEFT JOIN products p ON oi.product_id = p.id
        WHERE 1=1
    '''
    params = []
    if start_date:
        query += ' AND date(o.created_at) >= date(?)'
        params.append(start_date)
    if end_date:
        query += ' AND date(o.created_at) <= date(?)'
        params.append(end_date)
    query += ' ORDER BY o.created_at DESC'

    rows = db.execute(query, params).fetchall()
    header = ['订单号', '下单时间', '年级', '班级', '活动', '订单原价', '折扣金额', '订单实付',
              '商品名称', '数量', '单价', '商品小计', '备注']
    data = [[
        r['order_no'], r['created_at'], r['grade_name'] or '', r['class_name'] or '',
        r['activity_name'] or '', r['total_amount'], r['discount_amount'], r['final_amount'],
        r['product_name'] or '', r['quantity'] if r['quantity'] else 0,
        r['unit_price'] if r['unit_price'] else 0, r['subtotal'] if r['subtotal'] else 0,
        r['remark'] or ''
    ] for r in rows]

    fname = f'订单明细_{start_date or "全部"}_至_{end_date or "全部"}.csv'
    return _make_csv_response(header, data, fname)


@stats_bp.route('/export/products', methods=['GET'])
def export_products_sales():
    db = get_db()
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')

    query = '''
        SELECT p.id, p.name, c.name as category_name,
               COALESCE(SUM(oi.quantity), 0) as total_quantity,
               COALESCE(SUM(oi.subtotal), 0) as total_sales,
               COALESCE(SUM(oi.quantity * p.cost_price), 0) as total_cost,
               COALESCE(SUM(
                   oi.subtotal - oi.quantity * p.cost_price
                   - CASE WHEN o.total_amount > 0
                          THEN (oi.subtotal / o.total_amount) * o.discount_amount
                          ELSE 0 END
               ), 0) as total_profit
        FROM products p
        LEFT JOIN categories c ON p.category_id = c.id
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
    query += ' GROUP BY p.id, p.name, c.name ORDER BY total_quantity DESC'

    rows = db.execute(query, params).fetchall()
    header = ['商品ID', '商品名称', '分类', '销售数量', '销售额', '成本', '毛利']
    data = [[
        r['id'], r['name'], r['category_name'] or '', r['total_quantity'],
        round(r['total_sales'] or 0, 2), round(r['total_cost'] or 0, 2),
        round(r['total_profit'] or 0, 2)
    ] for r in rows]

    fname = f'商品销量_{start_date or "全部"}_至_{end_date or "全部"}.csv'
    return _make_csv_response(header, data, fname)


@stats_bp.route('/export/restocks', methods=['GET'])
def export_restocks():
    db = get_db()
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')

    query = '''
        SELECT sr.created_at, p.name as product_name, s.name as supplier_name,
               sr.quantity, sr.unit_cost, sr.total_cost, sr.remark
        FROM stock_records sr
        LEFT JOIN products p ON sr.product_id = p.id
        LEFT JOIN suppliers s ON sr.supplier_id = s.id
        WHERE 1=1
    '''
    params = []
    if start_date:
        query += ' AND date(sr.created_at) >= date(?)'
        params.append(start_date)
    if end_date:
        query += ' AND date(sr.created_at) <= date(?)'
        params.append(end_date)
    query += ' ORDER BY sr.created_at DESC'

    rows = db.execute(query, params).fetchall()
    header = ['补货时间', '商品名称', '供应商', '补货数量', '进货单价', '总费用', '备注']
    data = [[
        r['created_at'], r['product_name'] or '', r['supplier_name'] or '',
        r['quantity'], r['unit_cost'], r['total_cost'], r['remark'] or ''
    ] for r in rows]

    fname = f'补货明细_{start_date or "全部"}_至_{end_date or "全部"}.csv'
    return _make_csv_response(header, data, fname)
