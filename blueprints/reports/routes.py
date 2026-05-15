import io
import csv
from flask import render_template, request, send_file, flash, redirect, url_for
from flask_login import login_required
from extensions import db
from models import Sale, SaleItem, Product, Category
from datetime import datetime, timedelta
from sqlalchemy import func
from . import reports_bp


def get_date_range(period):
    now = datetime.utcnow()
    if period == 'daily':
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    elif period == 'weekly':
        start = now - timedelta(days=7)
    elif period == 'monthly':
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    elif period == 'yearly':
        start = now.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
    else:
        start = None
    return start, now


@reports_bp.route('/reports')
@login_required
def index():
    period = request.args.get('period', 'monthly')
    date_from = request.args.get('date_from', '')
    date_to = request.args.get('date_to', '')

    if date_from and date_to:
        try:
            start = datetime.strptime(date_from, '%Y-%m-%d')
            end = datetime.strptime(date_to, '%Y-%m-%d') + timedelta(days=1)
        except ValueError:
            start, end = get_date_range(period)
    else:
        start, end = get_date_range(period)

    query = Sale.query
    if start:
        query = query.filter(Sale.sale_date >= start, Sale.sale_date < end)

    sales = query.order_by(Sale.sale_date.desc()).all()
    delivered = [s for s in sales if s.status == 'delivered']

    total_revenue = sum(s.total_cost for s in delivered)
    total_sales = len(sales)
    delivered_count = len(delivered)
    cancelled_count = len([s for s in sales if s.status == 'cancelled'])

    # Top products in period
    top_products_query = db.session.query(
        Product.name,
        func.sum(SaleItem.quantity).label('qty'),
        func.sum(SaleItem.quantity * SaleItem.unit_price).label('revenue')
    ).join(SaleItem).join(Sale).filter(Sale.status == 'delivered')
    if start:
        top_products_query = top_products_query.filter(Sale.sale_date >= start, Sale.sale_date < end)
    top_products = top_products_query.group_by(Product.id).order_by(
        func.sum(SaleItem.quantity).desc()
    ).limit(10).all()

    return render_template('reports/index.html',
        sales=sales, period=period,
        total_revenue=total_revenue, total_sales=total_sales,
        delivered_count=delivered_count, cancelled_count=cancelled_count,
        top_products=top_products,
        date_from=date_from, date_to=date_to, start=start, end=end
    )


@reports_bp.route('/reports/export/csv')
@login_required
def export_csv():
    period = request.args.get('period', 'monthly')
    date_from = request.args.get('date_from', '')
    date_to = request.args.get('date_to', '')

    if date_from and date_to:
        try:
            start = datetime.strptime(date_from, '%Y-%m-%d')
            end = datetime.strptime(date_to, '%Y-%m-%d') + timedelta(days=1)
        except ValueError:
            start, end = get_date_range(period)
    else:
        start, end = get_date_range(period)

    query = Sale.query
    if start:
        query = query.filter(Sale.sale_date >= start, Sale.sale_date < end)
    sales = query.order_by(Sale.sale_date.desc()).all()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Sale ID', 'Customer Name', 'Customer Phone', 'Customer Address',
                     'Total Cost', 'Status', 'Sale Date'])

    for sale in sales:
        writer.writerow([
            sale.sale_id,
            sale.customer_name,
            sale.customer_phone or '',
            sale.customer_address or '',
            f'{sale.total_cost:.2f}',
            sale.status,
            sale.sale_date.strftime('%Y-%m-%d %H:%M')
        ])

    output.seek(0)
    return send_file(
        io.BytesIO(output.getvalue().encode('utf-8')),
        mimetype='text/csv',
        as_attachment=True,
        download_name=f'sales_report_{datetime.now().strftime("%Y%m%d")}.csv'
    )


@reports_bp.route('/reports/export/excel')
@login_required
def export_excel():
    try:
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment
    except ImportError:
        flash('openpyxl not installed.', 'danger')
        return redirect(url_for('reports.index'))

    period = request.args.get('period', 'monthly')
    date_from = request.args.get('date_from', '')
    date_to = request.args.get('date_to', '')

    if date_from and date_to:
        try:
            start = datetime.strptime(date_from, '%Y-%m-%d')
            end = datetime.strptime(date_to, '%Y-%m-%d') + timedelta(days=1)
        except ValueError:
            start, end = get_date_range(period)
    else:
        start, end = get_date_range(period)

    query = Sale.query
    if start:
        query = query.filter(Sale.sale_date >= start, Sale.sale_date < end)
    sales = query.order_by(Sale.sale_date.desc()).all()

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Sales Report'

    header_font = Font(bold=True, color='FFFFFF')
    header_fill = PatternFill(start_color='1a73e8', end_color='1a73e8', fill_type='solid')
    headers = ['Sale ID', 'Customer Name', 'Phone', 'Address', 'Total Cost', 'Status', 'Date']
    for col, h in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=h)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal='center')

    for row, sale in enumerate(sales, 2):
        ws.cell(row=row, column=1, value=sale.sale_id)
        ws.cell(row=row, column=2, value=sale.customer_name)
        ws.cell(row=row, column=3, value=sale.customer_phone or '')
        ws.cell(row=row, column=4, value=sale.customer_address or '')
        ws.cell(row=row, column=5, value=round(sale.total_cost, 2))
        ws.cell(row=row, column=6, value=sale.status)
        ws.cell(row=row, column=7, value=sale.sale_date.strftime('%Y-%m-%d %H:%M'))

    for col in ws.columns:
        max_len = max(len(str(cell.value or '')) for cell in col)
        ws.column_dimensions[col[0].column_letter].width = min(max_len + 4, 40)

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)
    return send_file(
        output,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name=f'sales_report_{datetime.now().strftime("%Y%m%d")}.xlsx'
    )


@reports_bp.route('/reports/export/pdf')
@login_required
def export_pdf():
    try:
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.lib import colors
        from reportlab.lib.units import inch
    except ImportError:
        flash('reportlab not installed.', 'danger')
        return redirect(url_for('reports.index'))

    period = request.args.get('period', 'monthly')
    date_from = request.args.get('date_from', '')
    date_to = request.args.get('date_to', '')

    if date_from and date_to:
        try:
            start = datetime.strptime(date_from, '%Y-%m-%d')
            end = datetime.strptime(date_to, '%Y-%m-%d') + timedelta(days=1)
        except ValueError:
            start, end = get_date_range(period)
    else:
        start, end = get_date_range(period)

    query = Sale.query
    if start:
        query = query.filter(Sale.sale_date >= start, Sale.sale_date < end)
    sales = query.order_by(Sale.sale_date.desc()).all()

    output = io.BytesIO()
    doc = SimpleDocTemplate(output, pagesize=landscape(A4))
    styles = getSampleStyleSheet()
    elements = []

    elements.append(Paragraph('Sales Report', styles['Title']))
    elements.append(Paragraph(f'Generated: {datetime.now().strftime("%Y-%m-%d %H:%M")}', styles['Normal']))
    elements.append(Spacer(1, 0.2 * inch))

    data = [['Sale ID', 'Customer', 'Phone', 'Total', 'Status', 'Date']]
    for sale in sales:
        data.append([
            sale.sale_id,
            sale.customer_name[:25],
            sale.customer_phone or '-',
            f'${sale.total_cost:.2f}',
            sale.status.capitalize(),
            sale.sale_date.strftime('%Y-%m-%d')
        ])

    table = Table(data, colWidths=[1.2*inch, 2*inch, 1.3*inch, 1*inch, 1*inch, 1.2*inch])
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1a73e8')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f8f9fa')]),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#dee2e6')),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
    ]))
    elements.append(table)
    doc.build(elements)
    output.seek(0)

    return send_file(
        output,
        mimetype='application/pdf',
        as_attachment=True,
        download_name=f'sales_report_{datetime.now().strftime("%Y%m%d")}.pdf'
    )


@reports_bp.route('/reports/inventory')
@login_required
def inventory_report():
    products = Product.query.join(Category).order_by(Category.name, Product.name).all()
    total_value = sum(p.price * p.stock_quantity for p in products)
    low_stock = [p for p in products if p.is_low_stock]
    return render_template('reports/inventory.html',
        products=products, total_value=total_value, low_stock=low_stock
    )


@reports_bp.route('/reports/inventory/export/csv')
@login_required
def export_inventory_csv():
    products = Product.query.join(Category).order_by(Category.name, Product.name).all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Product ID', 'Name', 'Category', 'Brand', 'Stock', 'Price', 'Value', 'Status'])
    for p in products:
        writer.writerow([
            p.product_id, p.name, p.category.name, p.brand or '',
            p.stock_quantity, f'{p.price:.2f}',
            f'{p.price * p.stock_quantity:.2f}', p.status
        ])
    output.seek(0)
    return send_file(
        io.BytesIO(output.getvalue().encode('utf-8')),
        mimetype='text/csv',
        as_attachment=True,
        download_name=f'inventory_{datetime.now().strftime("%Y%m%d")}.csv'
    )
