from flask import Blueprint, render_template

basic_bp = Blueprint('basic', __name__)


@basic_bp.route('/')
def index():
    return render_template('index.html')


@basic_bp.route('/products')
def products_page():
    return render_template('products.html')


@basic_bp.route('/orders')
def orders_page():
    return render_template('orders.html')


@basic_bp.route('/activities')
def activities_page():
    return render_template('activities.html')


@basic_bp.route('/stats')
def stats_page():
    return render_template('stats.html')
