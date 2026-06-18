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
        FROM orders WHERE date(created_at) = date('now') AND voided = 0
    ''').fetchone()

    total_products = db.execute('SELECT COUNT(*) as count FROM products').fetchone()['count']
    total_categories = db.execute('SELECT COUNT(*) as count FROM categories').fetchone()['count']
    low_stock_count = db.execute('''
        SELECT COUNT(*) as count FROM products WHERE stock <= warning_threshold
    ''').fetchone()['count']

    total_orders = db.execute('SELECT COUNT(*) as count FROM orders WHERE voided = 0').fetchone()['count']
    total_sales = db.execute('SELECT COALESCE(SUM(final_amount), 0) as total FROM orders WHERE voided = 0').fetchone()['total']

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
        LEFT JOIN orders o ON oi.order_id = o.id AND o.voided = 0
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

    where_orders = 'WHERE voided = 0'
    params_o = []
    if start_date:
        where_orders += ' AND date(created_at) >= date(?)'
        params_o.append(start_date)
    if end_date:
        where_orders += ' AND date(created_at) <= date(?)'
        params_o.append(end_date)

    where_items = 'WHERE o.voided = 0'
    params_i = []
    if start_date:
        where_items += ' AND date(o.created_at) >= date(?)'
        params_i.append(start_date)
    if end_date:
        where_items += ' AND date(o.created_at) <= date(?)'
        params_i.append(end_date)

    grades = db.execute('SELECT * FROM grades ORDER BY id').fetchall()
    result = []
    for g in grades:
        params_o_g = [g['id']] + params_o[:]
        order_stats = db.execute(f'''
            SELECT COUNT(*) as order_count,
                   COALESCE(SUM(final_amount), 0) as total_sales
            FROM orders
            WHERE grade_id = ?
            {(' AND ' + where_orders[6:]) if len(where_orders) > 12 else ''}
        ''', params_o_g).fetchone()

        params_q_g = [g['id']] + params_i[:]
        qty = db.execute(f'''
            SELECT COALESCE(SUM(oi.quantity), 0) as total_quantity
            FROM order_items oi
            JOIN orders o ON oi.order_id = o.id
            WHERE o.grade_id = ?
            {(' AND ' + where_items[10:]) if len(where_items) > 14 else ''}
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

    where_sql = 'WHERE o.grade_id = ? AND o.voided = 0'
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
        LEFT JOIN orders o ON oi.order_id = o.id AND o.voided = 0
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
        WHERE date(created_at) >= date('now', '-' || ? || ' days') AND voided = 0
        GROUP BY date(created_at)
        ORDER BY date ASC
    ''', (days,)).fetchall()

    return jsonify([dict(t) for t in trend])


@stats_bp.route('/profit/by-category', methods=['GET'])
def get_profit_by_category():
    db = get_db()
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')

    where_o = 'WHERE o.voided = 0'
    params = []
    if start_date:
        where_o += ' AND date(o.created_at) >= date(?)'
        params.append(start_date)
    if end_date:
        where_o += ' AND date(o.created_at) <= date(?)'
        params.append(end_date)

    where_clause = where_o.replace('WHERE', 'AND') if params else ''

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
        LEFT JOIN orders o ON oi.order_id = o.id AND o.voided = 0
        WHERE 1=1 {where_clause}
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

    where_orders = 'WHERE voided = 0'
    where_items = 'WHERE o.voided = 0'
    params_o = []
    params_i = []
    if start_date:
        where_orders += ' AND date(created_at) >= date(?)'
        where_items += ' AND date(o.created_at) >= date(?)'
        params_o.append(start_date)
        params_i.append(start_date)
    if end_date:
        where_orders += ' AND date(created_at) <= date(?)'
        where_items += ' AND date(o.created_at) <= date(?)'
        params_o.append(end_date)
        params_i.append(end_date)

    grades = db.execute('SELECT * FROM grades ORDER BY id').fetchall()
    result = []
    for g in grades:
        p_o = [g['id']] + params_o[:]
        p_i = [g['id']] + params_i[:]

        order_where = f'grade_id = ?'
        if params_o:
            order_where += ' AND ' + where_orders[6 + (12 if not params_o else 0):]
        else:
            order_where += ' AND voided = 0'

        sales_data = db.execute(f'''
            SELECT
                COUNT(*) as order_count,
                COALESCE(SUM(final_amount), 0) as total_sales
            FROM orders
            WHERE {order_where}
        ''', p_o).fetchone()

        items_where = f'o.grade_id = ?'
        if params_i:
            items_where += ' AND ' + where_items[10 + (14 if not params_i else 0):]
        else:
            items_where += ' AND o.voided = 0'

        profit_data = db.execute(f'''
            SELECT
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
            WHERE {items_where}
        ''', p_i).fetchone()

        sales = sales_data['total_sales'] or 0
        profit = profit_data['total_profit'] or 0
        cost = profit_data['total_cost'] or 0
        margin = round((profit / sales * 100), 2) if sales > 0 else 0
        result.append({
            'id': g['id'],
            'name': g['name'],
            'order_count': sales_data['order_count'],
            'total_sales': round(sales, 2),
            'total_cost': round(cost, 2),
            'total_profit': round(profit, 2),
            'profit_margin': margin
        })

    result.sort(key=lambda x: x['total_profit'], reverse=True)
    return jsonify(result)


@stats_bp.route('/reconciliation/monthly', methods=['GET'])
def get_monthly_reconciliation():
    db = get_db()
    month = request.args.get('month')

    if not month:
        from datetime import datetime
        month = datetime.now().strftime('%Y-%m')

    date_filter = f"strftime('%Y-%m', created_at) = ?"

    order_income = db.execute(f'''
        SELECT COALESCE(SUM(final_amount), 0) as total
        FROM orders WHERE {date_filter} AND voided = 0
    ''', (month,)).fetchone()['total']

    restock_expense = db.execute(f'''
        SELECT COALESCE(SUM(total_cost), 0) as total
        FROM stock_records WHERE {date_filter} AND voided = 0
    ''', (month,)).fetchone()['total']

    profit_loss = db.execute(f'''
        SELECT COALESCE(SUM(total_profit_loss), 0) as total
        FROM stock_takes WHERE {date_filter}
    ''', (month,)).fetchone()['total']

    total_profit = db.execute(f'''
        SELECT
            COALESCE(SUM(
                oi.subtotal - oi.quantity * p.cost_price
                - CASE WHEN o.total_amount > 0
                       THEN (oi.subtotal / o.total_amount) * o.discount_amount
                       ELSE 0 END
            ), 0) as total
        FROM orders o
        LEFT JOIN order_items oi ON o.id = oi.order_id
        LEFT JOIN products p ON oi.product_id = p.id
        WHERE strftime('%Y-%m', o.created_at) = ? AND o.voided = 0
    ''', (month,)).fetchone()['total']

    order_count = db.execute(f'''
        SELECT COUNT(*) as count FROM orders WHERE {date_filter} AND voided = 0
    ''', (month,)).fetchone()['count']

    restock_count = db.execute(f'''
        SELECT COUNT(*) as count FROM stock_records WHERE {date_filter} AND voided = 0
    ''', (month,)).fetchone()['count']

    take_count = db.execute(f'''
        SELECT COUNT(*) as count FROM stock_takes WHERE {date_filter}
    ''', (month,)).fetchone()['count']

    net_income = order_income - restock_expense + profit_loss

    return jsonify({
        'month': month,
        'order_income': round(order_income, 2),
        'restock_expense': round(restock_expense, 2),
        'inventory_profit_loss': round(profit_loss, 2),
        'total_profit': round(total_profit, 2),
        'net_income': round(net_income, 2),
        'order_count': order_count,
        'restock_count': restock_count,
        'stock_take_count': take_count
    })


@stats_bp.route('/export/reconciliation', methods=['GET'])
def export_reconciliation():
    db = get_db()
    month = request.args.get('month')
    if not month:
        from datetime import datetime
        month = datetime.now().strftime('%Y-%m')

    summary = get_monthly_reconciliation().get_json()

    date_filter = f"strftime('%Y-%m', o.created_at) = ?"
    order_rows = db.execute(f'''
        SELECT o.order_no, o.created_at, g.name as grade_name, c.name as class_name,
               o.final_amount, o.remark
        FROM orders o
        LEFT JOIN grades g ON o.grade_id = g.id
        LEFT JOIN classes c ON o.class_id = c.id
        WHERE {date_filter} AND o.voided = 0
        ORDER BY o.created_at DESC
    ''', (month,)).fetchall()

    restock_rows = db.execute(f'''
        SELECT sr.created_at, p.name as product_name, s.name as supplier_name,
               sr.quantity, sr.unit_cost, sr.total_cost, sr.remark
        FROM stock_records sr
        LEFT JOIN products p ON sr.product_id = p.id
        LEFT JOIN suppliers s ON sr.supplier_id = s.id
        WHERE strftime('%Y-%m', sr.created_at) = ? AND sr.voided = 0
        ORDER BY sr.created_at DESC
    ''', (month,)).fetchall()

    take_rows = db.execute(f'''
        SELECT st.take_no, st.created_at, st.total_items, st.total_diff,
               st.total_profit_loss, st.remark
        FROM stock_takes st
        WHERE strftime('%Y-%m', st.created_at) = ?
        ORDER BY st.created_at DESC
    ''', (month,)).fetchall()

    header = ['月度对账表 - ' + month]
    rows = [
        header,
        ['汇总项', '金额（元）', '备注'],
        ['订单收入', summary['order_income'], f"{summary['order_count']} 笔订单"],
        ['补货支出', -summary['restock_expense'], f"{summary['restock_count']} 笔补货"],
        ['盘盈盘亏', summary['inventory_profit_loss'], f"{summary['stock_take_count']} 次盘点"],
        ['商品毛利', summary['total_profit'], ''],
        ['净收益', summary['net_income'], '订单收入-补货支出+盘盈盘亏'],
        [],
        ['--- 订单明细 ---'],
        ['订单号', '时间', '年级', '班级', '实付金额', '备注'],
        *[[r['order_no'], r['created_at'], r['grade_name'] or '', r['class_name'] or '',
           r['final_amount'], r['remark'] or ''] for r in order_rows],
        [],
        ['--- 补货明细 ---'],
        ['时间', '商品', '供应商', '数量', '单价', '总费用', '备注'],
        *[[r['created_at'], r['product_name'] or '', r['supplier_name'] or '',
           r['quantity'], r['unit_cost'], r['total_cost'], r['remark'] or ''] for r in restock_rows],
        [],
        ['--- 盘点明细 ---'],
        ['盘点单号', '时间', '商品数', '差异件数', '盈亏金额', '备注'],
        *[[r['take_no'], r['created_at'], r['total_items'], r['total_diff'],
           r['total_profit_loss'], r['remark'] or ''] for r in take_rows],
    ]

    return _make_csv_response(['对账表'], rows, f'月度对账_{month}.csv')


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
    month = request.args.get('month')
    raw = request.args.get('__raw') == '1'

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
        WHERE o.voided = 0
    '''
    params = []
    if month:
        query += ' AND strftime(\'%Y-%m\', o.created_at) = ?'
        params.append(month)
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

    if raw:
        return jsonify({'header': header, 'rows': data})

    fname = f'订单明细_{month or start_date or "全部"}_至_{end_date or "全部"}.csv'
    return _make_csv_response(header, data, fname)


@stats_bp.route('/export/products', methods=['GET'])
def export_products_sales():
    db = get_db()
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')
    month = request.args.get('month')
    raw = request.args.get('__raw') == '1'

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
        LEFT JOIN orders o ON oi.order_id = o.id AND o.voided = 0
        WHERE 1=1
    '''
    params = []
    if month:
        query += ' AND (o.id IS NULL OR strftime(\'%Y-%m\', o.created_at) = ?)'
        params.append(month)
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

    if raw:
        return jsonify({'header': header, 'rows': data})

    fname = f'商品销量_{month or start_date or "全部"}_至_{end_date or "全部"}.csv'
    return _make_csv_response(header, data, fname)


@stats_bp.route('/export/restocks', methods=['GET'])
def export_restocks():
    db = get_db()
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')
    month = request.args.get('month')
    raw = request.args.get('__raw') == '1'

    query = '''
        SELECT sr.created_at, p.name as product_name, s.name as supplier_name,
               sr.quantity, sr.unit_cost, sr.total_cost, sr.remark, sr.id
        FROM stock_records sr
        LEFT JOIN products p ON sr.product_id = p.id
        LEFT JOIN suppliers s ON sr.supplier_id = s.id
        WHERE sr.voided = 0
    '''
    params = []
    if month:
        query += ' AND strftime(\'%Y-%m\', sr.created_at) = ?'
        params.append(month)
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
        r['quantity'], r['unit_cost'], r['total_cost'], r['remark'] or '', r['id']
    ] for r in rows]

    if raw:
        return jsonify({'header': header, 'rows': data})

    clean_data = [[d[0], d[1], d[2], d[3], d[4], d[5], d[6]] for d in data]
    fname = f'补货明细_{month or start_date or "全部"}_至_{end_date or "全部"}.csv'
    return _make_csv_response(header[:-1], clean_data, fname)
