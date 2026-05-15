from extensions import db
from datetime import datetime

class Product(db.Model):
    __tablename__ = 'products'

    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.String(20), unique=True, nullable=False)
    name = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=True)
    brand = db.Column(db.String(100), nullable=True)
    category_id = db.Column(db.Integer, db.ForeignKey('categories.id'), nullable=False)
    stock_quantity = db.Column(db.Integer, default=0, nullable=False)
    price = db.Column(db.Float, nullable=False)
    image = db.Column(db.String(255), nullable=True)
    status = db.Column(db.String(20), default='active')  # active, inactive, discontinued
    low_stock_threshold = db.Column(db.Integer, default=10)
    added_date = db.Column(db.DateTime, default=datetime.utcnow)
    updated_date = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    sale_items = db.relationship('SaleItem', backref='product', lazy=True)

    @property
    def is_low_stock(self):
        return self.stock_quantity <= self.low_stock_threshold

    @property
    def total_sold(self):
        from models.sale import SaleItem, Sale
        result = db.session.query(db.func.sum(SaleItem.quantity)).join(Sale).filter(
            SaleItem.product_id == self.id,
            Sale.status == 'delivered'
        ).scalar()
        return result or 0

    def generate_product_id(self):
        last = Product.query.order_by(Product.id.desc()).first()
        num = (last.id + 1) if last else 1
        return f'PRD{num:05d}'

    def __repr__(self):
        return f'<Product {self.name}>'
