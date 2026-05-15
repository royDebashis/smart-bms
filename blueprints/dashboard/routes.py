from flask import render_template, jsonify
from flask_login import login_required
from extensions import db
from models import Product, Category, Sale, SaleItem, ActivityLog
from datetime import datetime, timedelta
from sqlalchemy import func
from . import dashboard_bp


@dashboard_bp.route('/')
@dashboard_bp.route('/dashboard')
@login_required
def index():
    # Summary stats
    total_products = Product.query.filter_by(status='active').count()
    total_categories = Category.query.count()
    total_sales = Sale.query.count()

    total_revenue = db.session.query(func.sum(Sale.total_cost)).filter(
        Sale.status == 'delivered'
    ).scalar() or 0.0

    low_stock = Product.query.filter(
        Product.stock_quantity <= Product.low_stock_threshold,
        Product.status == 'active'
    ).order_by(Product.stock_quantity.asc()).limit(10).all()

    # Recent sales
    recent_sales = Sale.query.order_by(Sale.sale_date.desc()).limit(10).all()

    # Top selling products
    top_products = db.session.query(
        Product, func.sum(SaleItem.quantity).label('total_qty')
    ).join(SaleItem).join(Sale).filter(
        Sale.status == 'delivered'
    ).group_by(Product.id).order_by(func.sum(SaleItem.quantity).desc()).limit(5).all()

    # Pending sales count
    pending_sales = Sale.query.filter_by(status='pending').count()

    # Recent activity
    activity_logs = ActivityLog.query.order_by(ActivityLog.created_at.desc()).limit(10).all()

    return render_template('dashboard/index.html',
        total_products=total_products,
        total_categories=total_categories,
        total_sales=total_sales,
        total_revenue=total_revenue,
        low_stock=low_stock,
        recent_sales=recent_sales,
        top_products=top_products,
        pending_sales=pending_sales,
        activity_logs=activity_logs
    )


@dashboard_bp.route('/charts/monthly-sales')
@login_required
def monthly_sales_chart():
    """API endpoint for monthly sales chart data."""
    now = datetime.utcnow()
    months = []
    revenues = []
    counts = []

    for i in range(11, -1, -1):
        date = now - timedelta(days=i * 30)
        month_start = date.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        if month_start.month == 12:
            month_end = month_start.replace(year=month_start.year + 1, month=1, day=1)
        else:
            month_end = month_start.replace(month=month_start.month + 1, day=1)

        rev = db.session.query(func.sum(Sale.total_cost)).filter(
            Sale.status == 'delivered',
            Sale.sale_date >= month_start,
            Sale.sale_date < month_end
        ).scalar() or 0

        cnt = Sale.query.filter(
            Sale.status == 'delivered',
            Sale.sale_date >= month_start,
            Sale.sale_date < month_end
        ).count()

        months.append(month_start.strftime('%b %Y'))
        revenues.append(round(rev, 2))
        counts.append(cnt)

    return jsonify({'months': months, 'revenues': revenues, 'counts': counts})


@dashboard_bp.route('/charts/weekly-sales')
@login_required
def weekly_sales_chart():
    """API endpoint for last 7 days sales chart."""
    now = datetime.utcnow()
    days = []
    revenues = []

    for i in range(6, -1, -1):
        day_start = (now - timedelta(days=i)).replace(hour=0, minute=0, second=0, microsecond=0)
        day_end = day_start + timedelta(days=1)

        rev = db.session.query(func.sum(Sale.total_cost)).filter(
            Sale.status == 'delivered',
            Sale.sale_date >= day_start,
            Sale.sale_date < day_end
        ).scalar() or 0

        days.append(day_start.strftime('%a %d'))
        revenues.append(round(rev, 2))

    return jsonify({'days': days, 'revenues': revenues})


@dashboard_bp.route('/charts/category-inventory')
@login_required
def category_inventory_chart():
    """Products per category."""
    data = db.session.query(
        Category.name,
        func.count(Product.id).label('count')
    ).join(Product, Product.category_id == Category.id, isouter=True).group_by(Category.id).all()

    return jsonify({
        'labels': [d[0] for d in data],
        'values': [d[1] for d in data]
    })
