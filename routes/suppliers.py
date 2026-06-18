from flask import Blueprint, request, jsonify, g, current_app
import sqlite3

suppliers_bp = Blueprint('suppliers', __name__, url_prefix='/api/suppliers')


def get_db():
    if 'db' not in g:
        g.db = sqlite3.connect(current_app.config['DATABASE'])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@suppliers_bp.route('', methods=['GET'])
def get_suppliers():
    db = get_db()
    keyword = request.args.get('keyword', '') or request.args.get('search', '')
    query = 'SELECT * FROM suppliers WHERE 1=1'
    params = []
    if keyword:
        query += ' AND (name LIKE ? OR contact LIKE ? OR phone LIKE ?)'
        params.extend([f'%{keyword}%'] * 3)
    query += ' ORDER BY created_at DESC'
    suppliers = db.execute(query, params).fetchall()
    return jsonify([dict(s) for s in suppliers])


@suppliers_bp.route('/<int:supplier_id>', methods=['GET'])
def get_supplier(supplier_id):
    db = get_db()
    supplier = db.execute('SELECT * FROM suppliers WHERE id = ?', (supplier_id,)).fetchone()
    if not supplier:
        return jsonify({'error': '供应商不存在'}), 404

    stats = db.execute('''
        SELECT
            COUNT(*) as restock_count,
            COALESCE(SUM(total_cost), 0) as total_cost,
            MAX(created_at) as last_restock_at
        FROM stock_records WHERE supplier_id = ? AND voided = 0
    ''', (supplier_id,)).fetchone()

    recent_records = db.execute('''
        SELECT sr.*, p.name as product_name
        FROM stock_records sr
        LEFT JOIN products p ON sr.product_id = p.id
        WHERE sr.supplier_id = ? AND sr.voided = 0
        ORDER BY sr.created_at DESC
        LIMIT 10
    ''', (supplier_id,)).fetchall()

    result = dict(supplier)
    result['stats'] = dict(stats)
    result['recent_records'] = [dict(r) for r in recent_records]
    return jsonify(result)


@suppliers_bp.route('', methods=['POST'])
def create_supplier():
    db = get_db()
    data = request.json
    if not data.get('name'):
        return jsonify({'error': '供应商名称不能为空'}), 400
    try:
        cursor = db.execute('''
            INSERT INTO suppliers (name, contact, phone, address, remark)
            VALUES (?, ?, ?, ?, ?)
        ''', (
            data['name'],
            data.get('contact', ''),
            data.get('phone', ''),
            data.get('address', ''),
            data.get('remark', '')
        ))
        db.commit()
        supplier = db.execute('SELECT * FROM suppliers WHERE id = ?', (cursor.lastrowid,)).fetchone()
        return jsonify(dict(supplier)), 201
    except sqlite3.IntegrityError:
        return jsonify({'error': '供应商名称已存在'}), 400


@suppliers_bp.route('/<int:supplier_id>', methods=['PUT'])
def update_supplier(supplier_id):
    db = get_db()
    data = request.json
    supplier = db.execute('SELECT * FROM suppliers WHERE id = ?', (supplier_id,)).fetchone()
    if not supplier:
        return jsonify({'error': '供应商不存在'}), 404
    try:
        db.execute('''
            UPDATE suppliers SET name = ?, contact = ?, phone = ?, address = ?, remark = ?
            WHERE id = ?
        ''', (
            data.get('name', supplier['name']),
            data.get('contact', supplier['contact']),
            data.get('phone', supplier['phone']),
            data.get('address', supplier['address']),
            data.get('remark', supplier['remark']),
            supplier_id
        ))
        db.commit()
        updated = db.execute('SELECT * FROM suppliers WHERE id = ?', (supplier_id,)).fetchone()
        return jsonify(dict(updated))
    except sqlite3.IntegrityError:
        return jsonify({'error': '供应商名称已存在'}), 400


@suppliers_bp.route('/<int:supplier_id>', methods=['DELETE'])
def delete_supplier(supplier_id):
    db = get_db()
    supplier = db.execute('SELECT * FROM suppliers WHERE id = ?', (supplier_id,)).fetchone()
    if not supplier:
        return jsonify({'error': '供应商不存在'}), 404
    db.execute('UPDATE stock_records SET supplier_id = NULL WHERE supplier_id = ?', (supplier_id,))
    db.execute('DELETE FROM suppliers WHERE id = ?', (supplier_id,))
    db.commit()
    return jsonify({'message': '删除成功'})


@suppliers_bp.route('/stats/summary', methods=['GET'])
def get_suppliers_stats():
    db = get_db()
    keyword = request.args.get('keyword', '') or request.args.get('search', '')

    where_sql = 'WHERE 1=1'
    params = []
    if keyword:
        where_sql += ' AND (s.name LIKE ? OR s.contact LIKE ? OR s.phone LIKE ?)'
        params.extend([f'%{keyword}%'] * 3)

    stats = db.execute(f'''
        SELECT
            s.id,
            s.name,
            s.contact,
            s.phone,
            COUNT(sr.id) as restock_count,
            COALESCE(SUM(sr.total_cost), 0) as total_cost,
            MAX(sr.created_at) as last_restock_at
        FROM suppliers s
        LEFT JOIN stock_records sr ON s.id = sr.supplier_id AND sr.voided = 0
        {where_sql}
        GROUP BY s.id, s.name, s.contact, s.phone
        ORDER BY total_cost DESC
    ''', params).fetchall()
    return jsonify([dict(r) for r in stats])
