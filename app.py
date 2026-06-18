import os
from flask import Flask, g
from database import init_db, close_db

app = Flask(__name__)
app.config['DATABASE'] = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'stationery.db')


def get_db():
    if 'db' not in g:
        from database import get_db as _get_db
        return _get_db(app)
    return g.db


@app.teardown_appcontext
def teardown_db(exception):
    close_db(exception)


from routes.products import products_bp
from routes.orders import orders_bp
from routes.activities import activities_bp
from routes.stats import stats_bp
from routes.suppliers import suppliers_bp
from routes.inventory import inventory_bp
from routes.basic import basic_bp

app.register_blueprint(products_bp)
app.register_blueprint(orders_bp)
app.register_blueprint(activities_bp)
app.register_blueprint(stats_bp)
app.register_blueprint(suppliers_bp)
app.register_blueprint(inventory_bp)
app.register_blueprint(basic_bp)


if __name__ == '__main__':
    init_db()
    app.run(debug=True, port=5000)
