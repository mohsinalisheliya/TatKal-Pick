"""Ready-made, editable label designs + the data that fills them (product labels, storage-box labels)."""
from decimal import Decimal

from django.apps import apps as dj_apps
from django.urls import NoReverseMatch, reverse

from .models import StickerDesign

KINDS = {'sku': 'Product label (auto)', 'box': 'Storage box label (auto)',
         'fbp': 'FBP carton label (auto)', 'fbpu': 'FBP product barcode label (auto)'}
SIZES = {}      # kind: (width, height, across, gap). Everything is 50 x 25, 2 across, 3 gap
_n = [0]


def _id():
    _n[0] += 1
    return 'd%02d' % _n[0]


def _text(x, y, w, h, text, size, font='sans', bold=False, align='left', valign='top', color='#000000', ls=0):
    return {'id': _id(), 'type': 'text', 'x': x, 'y': y, 'w': w, 'h': h, 'rot': 0, 'text': text, 'font': font,
            'size': size, 'bold': bold, 'italic': False, 'underline': False, 'align': align, 'valign': valign,
            'color': color, 'ls': ls, 'lh': 1.1}


def _qr(x, y, w, h, text):
    return {'id': _id(), 'type': 'qr', 'x': x, 'y': y, 'w': w, 'h': h, 'rot': 0, 'text': text}


def _line(x, y, w, h=0.25):
    return {'id': _id(), 'type': 'line', 'x': x, 'y': y, 'w': w, 'h': h, 'rot': 0, 'color': '#000000'}


def default_elements(kind, logo_url=''):
    _n[0] = 0
    if kind == 'fbp':
        return [
            _qr(1.2, 3.5, 18, 18, '{carton}'),
            _text(20.7, 1.5, 28.1, 4, '{platform_name}', 6, bold=True, color='#444444'),
            _text(20.7, 5.4, 28.1, 5, '{carton}', 7, font='mono', bold=True),
            _line(20.7, 11.2, 28.1),
            _text(20.7, 12, 28.1, 5, 'BOX {boxno} OF {boxes}', 8.5, bold=True),
            _text(20.7, 17.2, 28.1, 3.5, '{destination}', 5),
            _text(20.7, 20.7, 28.1, 3.5, '{units} units  {date}', 5),
        ]
    if kind == 'fbpu':
        return [
            _qr(1.2, 3.5, 18, 18, '{barcode}'),
            _text(20.7, 3, 28.1, 5, '{barcode}', 7.5, font='mono', bold=True),
            _text(20.7, 9, 28.1, 4, '{platform_sku}', 6, font='mono'),
            _text(20.7, 13.5, 28.1, 8, '{name}', 5.5, bold=True),
        ]
    if kind == 'box':
        return [
            _qr(1.5, 3, 19, 19, 'BOX:{box}'),
            _text(22, 2, 26.5, 4, 'STORAGE BOX', 4.5, bold=True, color='#444444', ls=0.4),
            _text(22, 6.5, 26.5, 9, '{box}', 15, bold=True, valign='middle'),
            _line(22, 16.5, 26.5),
            _text(22, 17.5, 26.5, 5, '{brand}', 6, bold=True),
        ]
    els = [_qr(1.2, 3.5, 18, 18, '{sku}')]
    x = 20.7
    if logo_url:
        els.append({'id': _id(), 'type': 'image', 'x': x, 'y': 1.4, 'w': 7, 'h': 5, 'rot': 0, 'src': logo_url,
                    'fit': 'contain', 'lock': True})
        els.append(_text(x + 7.5, 1.2, 48.8 - x - 7.5, 6.5, '{name_upper}', 7, bold=True))
    else:
        els.append(_text(x, 1.2, 28.1, 6.5, '{name_upper}', 7, bold=True))
    els += [
        _text(x, 8.3, 28.1, 4, '{sku}', 5, font='mono', bold=True),
        _line(x, 15.6, 28.1),
        _text(x, 16.3, 15, 2, 'BATCH NO', 4, bold=True, color='#333333', ls=0.3),
        _text(x, 18.4, 15, 4, '{batch}', 6, bold=True),
        _text(40, 15.9, 9, 2, '{store_text}', 3.5, bold=True, align='center'),
        _qr(41.5, 18, 6, 6, '{store_url}'),
    ]
    return els


def ensure_design(kind, logo_url=''):
    d = StickerDesign.objects.filter(kind=kind).first()
    if d:
        if kind == 'fbp' and d.width_mm > 50:      # the old 100 x 50 carton label becomes 50 x 25
            d.width_mm, d.height_mm, d.cols, d.gap_mm = 50, 25, 2, 3
            d.elements = default_elements(kind, logo_url)
            d.save()
        return d
    w, h, c, g = SIZES.get(kind, (50, 25, 2, 3))
    d = StickerDesign(kind=kind, name=KINDS[kind], width_mm=w, height_mm=h, cols=c, gap_mm=g,
                      elements=default_elements(kind, logo_url))
    d.save()
    return d


def reset_design(d, logo_url=''):
    if d.kind in KINDS:
        w, h, c, g = SIZES.get(d.kind, (50, 25, 2, 3))
        d.width_mm, d.height_mm, d.cols, d.gap_mm = w, h, c, g
        d.elements = default_elements(d.kind, logo_url)
        d.save()
    return d


def _model(name, app='sku_manager'):
    try:
        return dj_apps.get_model(app, name)
    except LookupError:
        return None


def _settings():
    M = _model('AppSettings')
    try:
        return M.get_settings() if M else None
    except Exception:
        return None


def logo_url(request):
    s = _settings()
    try:
        if s and s.label_logo:
            return request.build_absolute_uri(s.label_logo.url)
    except Exception:
        pass
    return ''


def _money(v):
    try:
        v = Decimal(v)
    except Exception:
        return ''
    return str(int(v)) if v == v.to_integral_value() else str(v.quantize(Decimal('0.01')))


def _url(name, fallback='/'):
    try:
        return reverse(name)
    except NoReverseMatch:
        return fallback


def _int(v, lo, hi, default):
    try:
        return max(lo, min(hi, int(v)))
    except (TypeError, ValueError):
        return default


def build_job(request):
    """Reads ?type=sku&pk=..&batch=..&copies=..  or  ?type=box&boxes=1,2,3 and returns the job for the designer."""
    kind = request.GET.get('type', '')
    if kind not in KINDS:
        return {}
    if kind in ('fbp', 'fbpu'):
        job = _fbp_job(request, kind)
        if not job:
            return {}
        d = ensure_design(kind)
        job.update({'kind': kind, 'design_id': d.pk, 'count': sum(i['qty'] for i in job['items'])})
        return job
    s = _settings()
    brand = (getattr(s, 'brand_name', '') or '') if s else ''
    store = (getattr(s, 'meesho_store_url', '') or '') if s else ''
    logo = logo_url(request)
    items, title, back = [], '', '/'
    if kind == 'box':
        M = _model('StorageBox')
        if M is None:
            return {}
        qs = M.objects.all().order_by('name')
        ids = [i for i in request.GET.get('boxes', '').split(',') if i.isdigit()]
        if ids:
            qs = qs.filter(pk__in=ids)
        elif request.GET.get('box', '').isdigit():
            qs = qs.filter(pk=int(request.GET['box']))
        copies = _int(request.GET.get('copies'), 1, 500, 2)
        for b in qs:
            items.append({'label': b.name, 'qty': copies, 'vars': {
                'box': b.name, 'description': getattr(b, 'description', '') or '', 'brand': brand}})
        title, back = 'Storage box labels', _url('box_manager')
    else:
        K = _model('JewelrySKU')
        item = K.objects.select_related('storage_box').filter(
            pk=request.GET.get('pk'),
            is_listed=True,
        ).first() if K else None
        if item is None:
            return {}
        batches = item.batches.all().order_by('-created_at')
        batch = None
        if request.GET.get('batch', '').isdigit():
            batch = batches.filter(pk=int(request.GET['batch'])).first()
        batch = batch or batches.filter(status='active').first() or batches.first()
        copies = _int(request.GET.get('copies'), 1, 500, 0) or _int(getattr(batch, 'quantity', 0), 1, 500, 2)
        price = getattr(batch, 'selling_price', None) or item.selling_price
        items.append({'label': item.sku, 'qty': copies, 'vars': {
            'sku': item.sku, 'name': item.name, 'name_upper': item.name.upper(),
            'batch': (batch.batch_no if batch else item.batch_no) or '', 'mrp': _money(price),
            'category': item.category, 'size': item.size, 'color': item.color,
            'box': item.storage_box.name if item.storage_box_id else '', 'brand': brand,
            'store_url': store, 'store_text': 'VISIT STORE' if store else ''}})
        title, back = 'Label for ' + item.sku, _url('inventory_list')
    if not items:
        return {}
    d = ensure_design(kind, logo)
    return {'kind': kind, 'design_id': d.pk, 'title': title, 'items': items, 'back': back,
            'count': sum(i['qty'] for i in items)}


def _fbp_job(request, kind):
    pk = request.GET.get('pk', '')
    if not pk.isdigit():
        return None
    if kind == 'fbp':
        Sh = _model('FBPShipment', 'fbp')
        sh = Sh.objects.filter(pk=pk).first() if Sh else None
        if not sh:
            return None
        copies = _int(request.GET.get('copies'), 1, 20, 1)
        n = sh.boxes
        bx = {b.number: (b.awb, b.fba_box_id) for b in sh.box_rows.all()}
        items = [{'label': c, 'qty': copies, 'vars': {
            'carton': c, 'boxno': str(i), 'boxes': str(n), 'platform_name': sh.get_platform_display(),
            'destination': sh.destination, 'units': str(sh.units), 'date': sh.created_at.strftime('%d %b %Y'),
            'reference': sh.reference, 'awb': bx.get(i, ('', ''))[0], 'fba_box': bx.get(i, ('', ''))[1]}} for i, c in enumerate(sh.carton_codes, 1)]
        return {'title': 'Carton labels for ' + sh.code, 'items': items, 'back': _url_args('fbp_shipment', sh.pk)}
    L = _model('FBPListing', 'fbp')
    l = L.objects.select_related('sku').filter(pk=pk).first() if L else None
    if not l:
        return None
    copies = _int(request.GET.get('copies'), 1, 500, 2)
    code = l.barcode or l.platform_sku or l.sku.sku
    return {'title': 'Barcode label for ' + l.sku.sku, 'back': _url('fbp_listings'), 'items': [{'label': l.sku.sku, 'qty': copies, 'vars': {
        'barcode': code, 'platform_sku': l.platform_sku, 'product_id': l.product_id, 'name': l.sku.name,
        'sku': l.sku.sku, 'platform_name': l.get_platform_display()}}]}


def _url_args(name, *args):
    try:
        return reverse(name, args=args)
    except NoReverseMatch:
        return '/'
