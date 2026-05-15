import os
import uuid
from flask import render_template, redirect, url_for, flash, request, current_app, jsonify
from flask_login import login_required, current_user
from extensions import db
from models import Product, Category, ActivityLog
from datetime import datetime
from . import inventory_bp


def allowed_file(filename):
    allowed = current_app.config['ALLOWED_EXTENSIONS']
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in allowed


def save_image(file):
    if file and allowed_file(file.filename):
        ext = file.filename.rsplit('.', 1)[1].lower()
        filename = f'{uuid.uuid4().hex}.{ext}'
        upload_dir = current_app.config['UPLOAD_FOLDER']
        os.makedirs(upload_dir, exist_ok=True)
        file.save(os.path.join(upload_dir, filename))
        return filename
    return None


@inventory_bp.route('/inventory')
@login_required
def index():
    page = request.args.get('page', 1, type=int)
    search = request.args.get('search', '').strip()
    category_id = request.args.get('category', type=int)
    status_filter = request.args.get('status', '')
    sort_by = request.args.get('sort', 'added_date')
    order = request.args.get('order', 'desc')
    min_price = request.args.get('min_price', type=float)
    max_price = request.args.get('max_price', type=float)
    stock_status = request.args.get('stock_status', '')

    query = Product.query

    # Linear search by name, ID, brand, or category
    if search:
        query = query.join(Category).filter(
            db.or_(
                Product.name.ilike(f'%{search}%'),
                Product.product_id.ilike(f'%{search}%'),
                Product.brand.ilike(f'%{search}%'),
                Category.name.ilike(f'%{search}%')
            )
        )
    else:
        query = query.join(Category, isouter=True)

    if category_id:
        query = query.filter(Product.category_id == category_id)

    if status_filter:
        query = query.filter(Product.status == status_filter)

    if min_price is not None:
        query = query.filter(Product.price >= min_price)
    if max_price is not None:
        query = query.filter(Product.price <= max_price)

    if stock_status == 'low':
        query = query.filter(Product.stock_quantity <= Product.low_stock_threshold)
    elif stock_status == 'out':
        query = query.filter(Product.stock_quantity == 0)
    elif stock_status == 'in':
        query = query.filter(Product.stock_quantity > Product.low_stock_threshold)

    sort_map = {
        'name': Product.name,
        'price': Product.price,
        'stock': Product.stock_quantity,
        'added_date': Product.added_date
    }
    sort_col = sort_map.get(sort_by, Product.added_date)
    query = query.order_by(sort_col.desc() if order == 'desc' else sort_col.asc())

    products = query.paginate(page=page, per_page=current_app.config['ITEMS_PER_PAGE'], error_out=False)
    categories = Category.query.order_by(Category.name).all()

    stats = {
        'total': Product.query.count(),
        'active': Product.query.filter_by(status='active').count(),
        'low_stock': Product.query.filter(Product.stock_quantity <= Product.low_stock_threshold).count(),
        'out_of_stock': Product.query.filter_by(stock_quantity=0).count()
    }

    return render_template('inventory/index.html',
        products=products, categories=categories, stats=stats,
        search=search, category_id=category_id, status_filter=status_filter,
        sort_by=sort_by, order=order, stock_status=stock_status
    )


@inventory_bp.route('/inventory/add', methods=['GET', 'POST'])
@login_required
def add():
    categories = Category.query.order_by(Category.name).all()

    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        description = request.form.get('description', '').strip()
        brand = request.form.get('brand', '').strip()
        category_id = request.form.get('category_id', type=int)
        stock_quantity = request.form.get('stock_quantity', 0, type=int)
        price = request.form.get('price', 0.0, type=float)
        status = request.form.get('status', 'active')
        low_stock_threshold = request.form.get('low_stock_threshold', 10, type=int)

        if not name or not category_id or price <= 0:
            flash('Name, category, and valid price are required.', 'danger')
            return render_template('inventory/add.html', categories=categories)

        # Generate product ID
        last = Product.query.order_by(Product.id.desc()).first()
        num = (last.id + 1) if last else 1
        product_id = f'PRD{num:05d}'

        image_file = request.files.get('image')
        image_name = save_image(image_file)

        product = Product(
            product_id=product_id,
            name=name,
            description=description,
            brand=brand,
            category_id=category_id,
            stock_quantity=stock_quantity,
            price=price,
            status=status,
            low_stock_threshold=low_stock_threshold,
            image=image_name
        )
        db.session.add(product)
        ActivityLog.log('ADD_PRODUCT', f'Product {name} ({product_id}) added',
                        entity_type='product', user_id=current_user.id)
        db.session.commit()
        flash(f'Product "{name}" added successfully with ID {product_id}.', 'success')
        return redirect(url_for('inventory.index'))

    return render_template('inventory/add.html', categories=categories)


@inventory_bp.route('/inventory/<int:product_id_int>/edit', methods=['GET', 'POST'])
@login_required
def edit(product_id_int):
    product = Product.query.get_or_404(product_id_int)
    categories = Category.query.order_by(Category.name).all()

    if request.method == 'POST':
        product.name = request.form.get('name', '').strip()
        product.description = request.form.get('description', '').strip()
        product.brand = request.form.get('brand', '').strip()
        product.category_id = request.form.get('category_id', type=int)
        product.stock_quantity = request.form.get('stock_quantity', 0, type=int)
        product.price = request.form.get('price', 0.0, type=float)
        product.status = request.form.get('status', 'active')
        product.low_stock_threshold = request.form.get('low_stock_threshold', 10, type=int)
        product.updated_date = datetime.utcnow()

        image_file = request.files.get('image')
        if image_file and image_file.filename:
            new_image = save_image(image_file)
            if new_image:
                # Delete old image
                if product.image:
                    old_path = os.path.join(current_app.config['UPLOAD_FOLDER'], product.image)
                    if os.path.exists(old_path):
                        os.remove(old_path)
                product.image = new_image

        ActivityLog.log('EDIT_PRODUCT', f'Product {product.name} updated',
                        entity_type='product', entity_id=product.id, user_id=current_user.id)
        db.session.commit()
        flash(f'Product "{product.name}" updated successfully.', 'success')
        return redirect(url_for('inventory.detail', product_id_int=product.id))

    return render_template('inventory/edit.html', product=product, categories=categories)


@inventory_bp.route('/inventory/<int:product_id_int>')
@login_required
def detail(product_id_int):
    product = Product.query.get_or_404(product_id_int)
    return render_template('inventory/detail.html', product=product)


@inventory_bp.route('/inventory/<int:product_id_int>/delete', methods=['POST'])
@login_required
def delete(product_id_int):
    product = Product.query.get_or_404(product_id_int)
    name = product.name

    if product.image:
        img_path = os.path.join(current_app.config['UPLOAD_FOLDER'], product.image)
        if os.path.exists(img_path):
            os.remove(img_path)

    ActivityLog.log('DELETE_PRODUCT', f'Product {name} deleted',
                    entity_type='product', user_id=current_user.id)
    db.session.delete(product)
    db.session.commit()
    flash(f'Product "{name}" deleted.', 'success')
    return redirect(url_for('inventory.index'))


@inventory_bp.route('/categories', methods=['GET', 'POST'])
@login_required
def categories():
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        description = request.form.get('description', '').strip()
        if not name:
            flash('Category name is required.', 'danger')
        elif Category.query.filter_by(name=name).first():
            flash('Category already exists.', 'danger')
        else:
            cat = Category(name=name, description=description)
            db.session.add(cat)
            db.session.commit()
            flash(f'Category "{name}" created.', 'success')
        return redirect(url_for('inventory.categories'))

    all_cats = Category.query.order_by(Category.name).all()
    return render_template('inventory/categories.html', categories=all_cats)


@inventory_bp.route('/categories/<int:cat_id>/delete', methods=['POST'])
@login_required
def delete_category(cat_id):
    cat = Category.query.get_or_404(cat_id)
    if cat.products:
        flash('Cannot delete category with existing products.', 'danger')
    else:
        db.session.delete(cat)
        db.session.commit()
        flash(f'Category "{cat.name}" deleted.', 'success')
    return redirect(url_for('inventory.categories'))
