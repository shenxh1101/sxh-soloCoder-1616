import requests
import json
import random
from datetime import datetime, timedelta

BASE_URL = 'http://127.0.0.1:5000'


def add_products():
    products = [
        {'name': '中性笔（黑）', 'category_id': 1, 'stock': 200, 'cost_price': 1.5, 'sell_price': 3.0, 'warning_threshold': 20},
        {'name': '中性笔（蓝）', 'category_id': 1, 'stock': 150, 'cost_price': 1.5, 'sell_price': 3.0, 'warning_threshold': 20},
        {'name': '中性笔（红）', 'category_id': 1, 'stock': 80, 'cost_price': 1.5, 'sell_price': 3.0, 'warning_threshold': 20},
        {'name': '铅笔', 'category_id': 1, 'stock': 300, 'cost_price': 0.5, 'sell_price': 1.5, 'warning_threshold': 30},
        {'name': '荧光笔', 'category_id': 1, 'stock': 5, 'cost_price': 2.0, 'sell_price': 5.0, 'warning_threshold': 10},
        {'name': '作业本', 'category_id': 2, 'stock': 500, 'cost_price': 0.8, 'sell_price': 2.0, 'warning_threshold': 50},
        {'name': '笔记本（小）', 'category_id': 2, 'stock': 200, 'cost_price': 3.0, 'sell_price': 8.0, 'warning_threshold': 20},
        {'name': '笔记本（大）', 'category_id': 2, 'stock': 100, 'cost_price': 5.0, 'sell_price': 12.0, 'warning_threshold': 15},
        {'name': '错题本', 'category_id': 2, 'stock': 8, 'cost_price': 4.0, 'sell_price': 10.0, 'warning_threshold': 10},
        {'name': '双肩书包', 'category_id': 3, 'stock': 30, 'cost_price': 50.0, 'sell_price': 128.0, 'warning_threshold': 5},
        {'name': '拉杆书包', 'category_id': 3, 'stock': 15, 'cost_price': 80.0, 'sell_price': 198.0, 'warning_threshold': 3},
        {'name': '水彩笔（24色）', 'category_id': 4, 'stock': 60, 'cost_price': 8.0, 'sell_price': 20.0, 'warning_threshold': 10},
        {'name': '蜡笔（36色）', 'category_id': 4, 'stock': 40, 'cost_price': 10.0, 'sell_price': 25.0, 'warning_threshold': 8},
        {'name': '素描本', 'category_id': 4, 'stock': 25, 'cost_price': 6.0, 'sell_price': 15.0, 'warning_threshold': 5},
        {'name': '订书机', 'category_id': 5, 'stock': 20, 'cost_price': 5.0, 'sell_price': 15.0, 'warning_threshold': 5},
        {'name': '文件夹', 'category_id': 5, 'stock': 100, 'cost_price': 1.0, 'sell_price': 3.0, 'warning_threshold': 15},
        {'name': '便利贴', 'category_id': 5, 'stock': 150, 'cost_price': 1.5, 'sell_price': 4.0, 'warning_threshold': 20},
    ]
    
    added = []
    for p in products:
        try:
            res = requests.post(f'{BASE_URL}/api/products', json=p)
            if res.status_code == 201:
                added.append(res.json())
                print(f'添加商品: {p["name"]}')
        except Exception as e:
            print(f'添加失败 {p["name"]}: {e}')
    return added


def add_activities():
    activities = [
        {'name': '开学大促', 'start_date': '2026-02-15', 'end_date': '2026-03-15', 'description': '新学期开学季优惠活动'},
        {'name': '六一特惠', 'start_date': '2026-05-25', 'end_date': '2026-06-10', 'description': '儿童节特别优惠'},
    ]
    added = []
    for a in activities:
        try:
            res = requests.post(f'{BASE_URL}/api/activities', json=a)
            if res.status_code == 201:
                added.append(res.json())
                print(f'添加活动: {a["name"]}')
        except Exception as e:
            print(f'添加活动失败: {e}')
    return added


def add_classes():
    grades = [1, 2, 3, 4, 5, 6]
    classes_per_grade = ['1班', '2班', '3班']
    added = []
    for grade_id in grades:
        for cls_name in classes_per_grade:
            try:
                res = requests.post(f'{BASE_URL}/api/orders/classes', json={
                    'name': cls_name,
                    'grade_id': grade_id
                })
                if res.status_code == 201:
                    added.append(res.json())
                    print(f'添加班级: {grade_id}年级{cls_name}')
            except Exception as e:
                print(f'添加班级失败: {e}')
    return added


def add_sample_orders(products, classes, activities):
    print('\n生成示例订单...')
    
    product_ids = [p['id'] for p in products]
    class_ids = [c['id'] for c in classes]
    
    for i in range(15):
        grade_id = random.choice([1, 2, 3, 4, 5, 6])
        grade_classes = [c for c in classes if c['grade_id'] == grade_id]
        if not grade_classes:
            continue
        cls = random.choice(grade_classes)
        
        num_items = random.randint(2, 6)
        selected_products = random.sample(products, min(num_items, len(products)))
        
        items = []
        for p in selected_products:
            qty = random.randint(10, 60)
            items.append({
                'product_id': p['id'],
                'quantity': qty
            })
        
        activity_id = random.choice([None, None, activities[0]['id']]) if activities else None
        
        order_data = {
            'items': items,
            'grade_id': grade_id,
            'class_id': cls['id'],
            'activity_id': activity_id,
            'order_type': 'class',
            'remark': f'班级采购订单 #{i+1}'
        }
        
        try:
            res = requests.post(f'{BASE_URL}/api/orders', json=order_data)
            if res.status_code == 201:
                order = res.json()
                print(f'创建订单 {order["order_no"]}: ¥{order["final_amount"]:.2f}')
        except Exception as e:
            print(f'创建订单失败: {e}')


if __name__ == '__main__':
    print('=' * 50)
    print('开始添加测试数据...')
    print('=' * 50)
    
    products = add_products()
    print(f'\n共添加 {len(products)} 个商品\n')
    
    activities = add_activities()
    print(f'\n共添加 {len(activities)} 个活动\n')
    
    classes = add_classes()
    print(f'\n共添加 {len(classes)} 个班级\n')
    
    add_sample_orders(products, classes, activities)
    
    print('\n' + '=' * 50)
    print('测试数据添加完成！')
    print('=' * 50)
