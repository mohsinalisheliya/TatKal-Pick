"""Universal scanner: scan or type any code used in Tatkal Pick and see what it is."""
import re
from decimal import Decimal

from django.apps import apps as dj
from django.http import JsonResponse
from django.shortcuts import render
from django.urls import NoReverseMatch, reverse

from accounts.decorators import role_required

admin_only = role_required('admin')


def _m(label, name):
    try:
        return dj.get_model(label, name)
    except LookupError:
        return None


def _u(name, *args, q=''):
    try:
        return reverse(name, args=args) + q
    except NoReverseMatch:
        return ''


def _money(v):
    try:
        v = Decimal(v)
    except Exception:
        return '-'
    return 'Rs ' + (str(int(v)) if v == v.to_integral_value() else str(v.quantize(Decimal('0.01'))))


def _links(*pairs):
    return [{'label': l, 'url': u} for l, u in pairs if u]


def _product(p):
    facts = [['Product', p.name], ['Stock', str(p.stock)],
             ['Location', ' / '.join(x for x in ((p.storage_box.name if p.storage_box_id else ''), getattr(p, 'section_name', '')) if x) or '-'],
             ['Selling price', _money(p.selling_price)], ['Buying price', _money(p.purchase_price)]]
    bl = []
    for b in p.batches.order_by('created_at')[:6]:
        bl.append('%s: %s pcs%s' % (b.batch_no, b.quantity, '' if b.status == 'active' else ' (%s)' % b.status))
    if bl:
        facts.append(['Batches', ' | '.join(bl)])
    L = _m('fbp', 'FBPListing')
    if L:
        from fbp import services as sv
        at = [(r['l'].get_platform_display(), r['at']) for r in sv.stock_rows() if r['l'].sku_id == p.pk]
        if at:
            facts.append(['At platforms (FBP)', ' | '.join('%s: %d' % a for a in at)])
    D = _m('sku_manager', 'DispatchLog')
    if D:
        d = D.objects.filter(sku=p).first()
        if d:
            facts.append(['Last dispatched', '%s x%d on %s' % (d.platform_name, d.quantity, d.dispatched_at.strftime('%d %b %Y'))])
    return {'type': 'Product', 'icon': 'gem', 'title': p.sku, 'subtitle': p.name, 'facts': facts,
            'warn': 'Out of stock' if p.stock == 0 else '',
            'links': _links(('Print label', _u('stickers_home', q='?type=sku&pk=%d' % p.pk)))}


def _shipment(sh, carton=''):
    facts = [['Platform', sh.get_platform_display()], ['Status', sh.get_status_display()], ['Units', str(sh.units)],
             ['Cartons', str(sh.boxes)]]
    if sh.destination:
        facts.append(['Destination', sh.destination])
    if sh.ship_date:
        facts.append(['Shipping date', sh.ship_date.strftime('%d %b %Y')])
    if sh.reference:
        facts.append(['Shipment ID', sh.reference])
    for b in sh.box_rows.all():
        if not carton or carton == b.code:
            facts.append(['Box %d' % b.number, '%d pcs | AWB %s | FBA %s' % (b.qty, b.awb or '-', b.fba_box_id or '-')])
    return {'type': 'FBP carton' if carton else 'FBP shipment', 'icon': 'box', 'title': carton or sh.code,
            'subtitle': sh.get_platform_display(), 'facts': facts, 'warn': '',
            'links': _links(('Open shipment', _u('fbp_shipment', sh.pk)))}


def find(code):
    out = []
    c = code.strip()
    if not c:
        return out
    up = c.upper()
    P, B, Box = _m('sku_manager', 'JewelrySKU'), _m('sku_manager', 'StockBatch'), _m('sku_manager', 'StorageBox')
    # storage box  (BOX:NAME or just the box name)
    if Box:
        name = c[4:].strip() if up.startswith('BOX:') else c
        for bx in Box.objects.filter(name__iexact=name)[:2]:
            allp = list(P.objects.filter(storage_box=bx, is_listed=True).order_by('sku')) if P else []
            skus = allp[:12]
            tot = sum(s.stock for s in allp)
            out.append({'type': 'Storage box', 'icon': 'archive', 'title': bx.name, 'subtitle': '%d product(s), %d pieces' % (len(allp), tot),
                        'facts': [[s.sku, '%s | stock %d' % (s.name, s.stock)] for s in skus], 'warn': '',
                        'links': _links(('Print box label', _u('stickers_home', q='?type=box&box=%d' % bx.pk)), ('Box manager', _u('box_manager')))})
    # product
    if P:
        for p in P.objects.select_related('storage_box').filter(sku__iexact=c, is_listed=True)[:3]:
            out.append(_product(p))
    # batch number
    if B and not out:
        for b in B.objects.select_related('sku').filter(batch_no__iexact=c, sku__is_listed=True)[:5]:
            r = _product(b.sku)
            r['type'], r['subtitle'] = 'Batch', 'Batch %s | %d pcs | %s' % (b.batch_no, b.quantity, b.status)
            out.append(r)
    # FBP codes
    S = _m('fbp', 'FBPShipment')
    if S:
        m = re.match(r'^(FBP-[A-Z]{3}-\d{4})(-B(\d+))?$', up)
        if m:
            sh = S.objects.prefetch_related('box_rows').filter(code=m.group(1)).first()
            if sh:
                out.append(_shipment(sh, up if m.group(2) else ''))
        BX = _m('fbp', 'FBPBox')
        if BX:
            for bx in BX.objects.select_related('shipment').filter(awb__iexact=c)[:3]:
                r = _shipment(bx.shipment, bx.code)
                r['type'] = 'Courier AWB'
                out.append(r)
            for bx in BX.objects.select_related('shipment').filter(fba_box_id__iexact=c)[:3]:
                r = _shipment(bx.shipment, bx.code)
                r['type'] = 'FBA box ID'
                out.append(r)
        L = _m('fbp', 'FBPListing')
        if L:
            from django.db.models import Q
            for l in L.objects.select_related('sku').filter(
                Q(barcode__iexact=c) | Q(platform_sku__iexact=c) | Q(product_id__iexact=c),
                sku__is_listed=True,
            )[:3]:
                r = _product(l.sku)
                r['type'] = 'FBP listing (%s)' % l.get_platform_display()
                out.append(r)
    # marketplace order
    O = _m('sku_manager', 'MarketplaceOrder')
    if O:
        for o in O.objects.select_related('sku').filter(order_id__iexact=c)[:3]:
            out.append({'type': 'Order', 'icon': 'receipt', 'title': o.order_id, 'subtitle': o.platform_name,
                        'facts': [['Status', o.get_status_display()], ['Product', o.seller_sku], ['Quantity', str(o.quantity)],
                                  ['Customer', o.customer_name or '-']], 'warn': 'Cancelled / RTO' if o.status == 'cancelled' else '', 'links': []})
    # bill
    Bill = _m('bills', 'Bill')
    if Bill:
        for b in Bill.objects.filter(bill_no__iexact=c)[:3]:
            out.append({'type': 'Bill', 'icon': 'file', 'title': '%s #%s' % (b.party, b.bill_no), 'subtitle': b.get_kind_display(),
                        'facts': [['Date', b.bill_date.strftime('%d %b %Y')], ['Amount', _money(b.amount)], ['Status', b.get_status_display()]],
                        'warn': '', 'links': _links(('Open bill', _u('bill_view', b.pk)))})
    return out


@admin_only
def home(request):
    return render(request, 'scanner/home.html', {'active_page': 'scanner', 'first': request.GET.get('code', '')})


@admin_only
def lookup(request):
    code = (request.GET.get('code') or '').strip()[:200]
    res = find(code)
    return JsonResponse({'code': code, 'found': bool(res), 'results': res})
