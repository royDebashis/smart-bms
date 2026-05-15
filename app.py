import os
from flask import Flask, redirect, url_for
from config import Config
from extensions import db, login_manager
from models import User


def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)

    # Initialize extensions
    db.init_app(app)
    login_manager.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        return User.query.get(int(user_id))

    # Register blueprints
    from blueprints.auth import auth_bp
    from blueprints.dashboard import dashboard_bp
    from blueprints.inventory import inventory_bp
    from blueprints.sales import sales_bp
    from blueprints.reports import reports_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(inventory_bp)
    app.register_blueprint(sales_bp)
    app.register_blueprint(reports_bp)

    @app.route('/')
    def root():
        return redirect(url_for('dashboard.index'))

    # Create tables and seed data
    with app.app_context():
        db.create_all()
        _seed_data()

    return app


def _seed_data():
    """Create default admin user and sample data if DB is empty."""
    from models import User, Category, Product
    from datetime import datetime

    if User.query.first():
        return

    # Default admin
    admin = User(username='admin', email='admin@smartbms.com', role='admin')
    admin.set_password('admin123')
    db.session.add(admin)

    # Staff user
    staff = User(username='staff', email='staff@smartbms.com', role='staff')
    staff.set_password('staff123')
    db.session.add(staff)

    # Categories

    cats = {}
    for name, desc in categories_data:
        cat = Category(name=name, description=desc)
        db.session.add(cat)
        db.session.flush()
        cats[name] = cat.id

    # Sample products

    for i, (name, desc, brand, cat_name, stock, price, threshold) in enumerate(products_data, 1):
        p = Product(
            product_id=f'PRD{i:05d}',
            name=name,
            description=desc,
            brand=brand,
            category_id=cats[cat_name],
            stock_quantity=stock,
            price=price,
            low_stock_threshold=threshold,
            status='active'
        )
        db.session.add(p)

    db.session.commit()


if __name__ == '__main__':
    app = create_app()
    port = int(os.environ.get('PORT', 8000))
    app.run(host='0.0.0.0', port=port, debug=False)
