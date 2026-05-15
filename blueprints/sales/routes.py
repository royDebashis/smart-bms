from flask import render_template, redirect, url_for, flash, request, current_app, jsonify
from flask_login import login_required, current_user
from extensions import db
from models import Sale, SaleItem, Product, ActivityLog
from datetime import datetime, timedelta
from sqlalchemy import func
from . import sales_bp


def binary_search_sale(sale_id_str):
    """Binary search for sale by sale_id string."""
    sales = Sale.query.order_by(Sale.sale_id).all()
    low, high = 0, len(sales) - 1
    while low <= high:
        mid = (low + high) // 2
        if sales[mid].sale_id == sale_id_str:
            return sales[mid]
        elif sales[mid].sale_id < sale_id_str:
            low = mid + 1
        else:
            high = mid - 1
    return None


@sales_bp.route('/sales')
@login_required
def index():
    page = request.args.get('page', 1, type=int)
    search = request.args.get('search', '').strip()
    status_filter = request.args.get('status', '')
    date_from = request.args.get('date_from', '')
    date_to = request.args.get('date_to', '')
    phone_filter = request.args.get('phone', '').strip()

    query = Sale.query

    # Binary search for sale ID
    if search:
        if search.upper().startswith('SLE'):
            result = binary_search_sale(search.upper())
            if result:
                query = Sale.query.filter(Sale.id == result.id)
            else:
                query = Sale.query.filter(Sale.id == -1)
        else:
            query = query.filter(
                db.or_(
                    Sale.sale_id.ilike(f'%{search}%'),
                    Sale.customer_name.ilike(f'%{search}%')
                )
            )

    if status_filter:
        query = query.filter(Sale.status == status_filter)

    if phone_filter:
        query = query.filter(Sale.customer_phone.ilike(f'%{phone_filter}%'))

    if date_from:
        try:
            dt_from = datetime.strptime(date_from, '%Y-%m-%d')
            query = query.filter(Sale.sale_date >= dt_from)
        except ValueError:
            pass

    if date_to:
        try:
            dt_to = datetime.strptime(date_to, '%Y-%m-%d') + timedelta(days=1)
            query = query.filter(Sale.sale_date < dt_to)
        except ValueError:
            pass

    query = query.order_by(Sale.sale_date.desc())
    sales = query.paginate(page=page, per_page=current_app.config['ITEMS_PER_PAGE'], error_out=False)

    stats = {
        'total': Sale.query.count(),
        'pending': Sale.query.filter_by(status='pending').count(),
        'delivered': Sale.query.filter_by(status='delivered').count(),
        'cancelled': Sale.query.filter_by(status='cancelled').count(),
        'revenue': db.session.query(func.sum(Sale.total_cost)).filter_by(status='delivered').scalar() or 0
    }

    return render_template('sales/index.html',
        sales=sales, stats=stats,
        search=search, status_filter=status_filter,
        date_from=date_from, date_to=date_to, phone_filter=phone_filter
    )


@sales_bp.route('/sales/create', methods=['GET', 'POST'])
@login_required
def create():
    products = Product.query.filter(
        Product.status == 'active',
        Product.stock_quantity > 0
    ).order_by(Product.name).all()

    if request.method == 'POST':
        customer_name = request.form.get('customer_name', '').strip()
        customer_phone = request.form.get('customer_phone', '').strip()
        customer_address = request.form.get('customer_address', '').strip()
        notes = request.form.get('notes', '').strip()
        product_ids = request.form.getlist('product_id[]')
        quantities = request.form.getlist('quantity[]')

        if not customer_name:
            flash('Customer name is required.', 'danger')
            return render_template('sales/create.html', products=products)

        if not product_ids:
            flash('Add at least one product.', 'danger')
            return render_template('sales/create.html', products=products)

        # Generate sale ID
        last = Sale.query.order_by(Sale.id.desc()).first()
        num = (last.id + 1) if last else 1
        sale_id_str = f'SLE{num:06d}'

        sale = Sale(
            sale_id=sale_id_str,
            customer_name=customer_name,
            customer_phone=customer_phone,
            customer_address=customer_address,
            notes=notes,
            status='pending',
            created_by=current_user.id
        )
        db.session.add(sale)
        db.session.flush()

        total = 0.0
        for pid, qty_str in zip(product_ids, quantities):
            product = Product.query.get(int(pid))
            qty = int(qty_str) if qty_str.isdigit() else 1
            if product and qty > 0:
                item = SaleItem(
                    sale_id=sale.id,
                    product_id=product.id,
                    quantity=qty,
                    unit_price=product.price
                )
                db.session.add(item)
                total += product.price * qty

        sale.total_cost = total
        ActivityLog.log('CREATE_SALE', f'Sale {sale_id_str} created for {customer_name}',
                        entity_type='sale', entity_id=sale.id, user_id=current_user.id)
        db.session.commit()
        flash(f'Sale {sale_id_str} created successfully.', 'success')
        return redirect(url_for('sales.detail', sale_id=sale.id))

    return render_template('sales/create.html', products=products)


@sales_bp.route('/sales/<int:sale_id>')
@login_required
def detail(sale_id):
    sale = Sale.query.get_or_404(sale_id)
    return render_template('sales/detail.html', sale=sale)


@sales_bp.route('/sales/<int:sale_id>/update-status', methods=['POST'])
@login_required
def update_status(sale_id):
    sale = Sale.query.get_or_404(sale_id)
    new_status = request.form.get('status')

    if new_status not in ('pending', 'delivered', 'cancelled'):
        flash('Invalid status.', 'danger')
        return redirect(url_for('sales.detail', sale_id=sale_id))

    old_status = sale.status

    # Handle stock changes on status transition
    if new_status == 'delivered' and old_status != 'delivered':
        for item in sale.items:
            product = Product.query.get(item.product_id)
            if product:
                product.stock_quantity = max(0, product.stock_quantity - item.quantity)
                product.updated_date = datetime.utcnow()

    elif old_status == 'delivered' and new_status == 'cancelled':
        # Restore stock
        for item in sale.items:
            product = Product.query.get(item.product_id)
            if product:
                product.stock_quantity += item.quantity
                product.updated_date = datetime.utcnow()

    elif new_status == 'cancelled' and old_status != 'delivered':
        pass  # No stock change needed

    sale.status = new_status
    sale.updated_at = datetime.utcnow()
    ActivityLog.log('UPDATE_SALE_STATUS',
                    f'Sale {sale.sale_id} status changed from {old_status} to {new_status}',
                    entity_type='sale', entity_id=sale.id, user_id=current_user.id)
    db.session.commit()
    flash(f'Sale status updated to {new_status}.', 'success')
    return redirect(url_for('sales.detail', sale_id=sale_id))


@sales_bp.route('/sales/<int:sale_id>/delete', methods=['POST'])
@login_required
def delete(sale_id):
    sale = Sale.query.get_or_404(sale_id)
    if sale.status == 'delivered':
        flash('Cannot delete a delivered sale.', 'danger')
        return redirect(url_for('sales.detail', sale_id=sale_id))

    ActivityLog.log('DELETE_SALE', f'Sale {sale.sale_id} deleted',
                    entity_type='sale', user_id=current_user.id)
    db.session.delete(sale)
    db.session.commit()
    flash('Sale deleted.', 'success')
    return redirect(url_for('sales.index'))


@sales_bp.route('/api/product/<int:product_id>/price')
@login_required
def get_product_price(product_id):
    product = Product.query.get_or_404(product_id)
    return jsonify({'price': product.price, 'stock': product.stock_quantity, 'name': product.name})
