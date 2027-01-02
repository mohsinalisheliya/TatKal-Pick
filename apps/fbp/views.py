"""FBP - Fulfilled by Platform (Amazon FBA, Flipkart, Meesho). Admin only."""
import csv
import datetime
import json

from django.contrib import messages
from django.db import transaction
from django.db.models import Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.decorators import role_required

from .forms import ListingForm
from .models import PLATFORM_NAME, PLATFORMS, FBPBox, FBPListing, FBPMovement, FBPShipment, FBPShipmentItem
from . import services as sv

admin_only = role_required('admin')


def _ctx(request, tab, **kw):
    d = {'active_page': 'fbp', 'tab': tab, 'platforms': PLATFORMS}
    d.update(kw)
    return d


@admin_only
def home(request):
    rows = sv.stock_rows()
    cards = []
    for code, name in PLATFORMS:
        r = [x for x in rows if x['l'].platform == code]
        cards.append({'code': code, 'name': name, 'listings': len(r), 'at': sum(x['at'] for x in r), 'sold': sum(x['sold'] for x in r),
                      'low': sum(1 for x in r if x['low']),
                      'open': FBPShipment.objects.filter(platform=code, status__in=('draft', 'shipped')).count()})
    shipments = FBPShipment.objects.prefetch_related('items')[:12]
    alerts = [x for x in rows if x['low']][:12]
    return render(request, 'fbp/home.html', _ctx(request, 'home', cards=cards, shipments=shipments, alerts=alerts))


@admin_only
def find_code(request):
    """Scan or type any FBP code (shipment or carton) and jump to it."""
    code = (request.GET.get('code') or '').strip().upper()
    if code:
        base = code.split('-B')[0] if '-B' in code else code
        sh = FBPShipment.objects.filter(code=base).first()
        if sh:
            return redirect('fbp_carton', code=code) if '-B' in code else redirect('fbp_shipment', pk=sh.pk)
        messages.error(request, 'No FBP shipment with code %s.' % code)
    return redirect('fbp_home')


# ---------- listings ----------
@admin_only
def listings(request):
    plat = request.GET.get('platform', '')
    qs = FBPListing.objects.select_related('sku').filter(sku__is_listed=True)
    if plat in PLATFORM_NAME:
        qs = qs.filter(platform=plat)
    return render(request, 'fbp/listings.html', _ctx(request, 'listings', items=qs, plat=plat))


@admin_only
def listing_edit(request, pk=None):
    obj = get_object_or_404(FBPListing.objects.filter(sku__is_listed=True), pk=pk) if pk else None
    initial = {}
    if not obj:
        initial = {'platform': request.GET.get('platform', 'amazon'), 'sku': request.GET.get('sku')}
    form = ListingForm(request.POST or None, instance=obj, initial=initial)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Saved.')
        return redirect('fbp_listings')
    return render(request, 'fbp/listing_form.html', _ctx(request, 'listings', form=form, obj=obj))


@admin_only
@require_POST
def listing_delete(request, pk):
    FBPListing.objects.filter(pk=pk).delete()
    messages.success(request, 'Listing removed.')
    return redirect('fbp_listings')


# ---------- stock at platform ----------
@admin_only
def stock(request):
    plat = request.GET.get('platform', '')
    if request.method == 'POST':
        try:
            sv.record_movement(int(request.POST.get('sku')), request.POST.get('platform'), request.POST.get('kind'),
                               int(request.POST.get('qty') or 0), request.POST.get('note', ''))
            messages.success(request, 'Stock updated.')
        except (sv.FBPError, ValueError) as e:
            messages.error(request, str(e))
        return redirect(request.get_full_path())
    rows = sv.stock_rows(plat if plat in PLATFORM_NAME else None)
    return render(request, 'fbp/stock.html', _ctx(request, 'stock', rows=rows, plat=plat,
                                                  moves=FBPMovement.objects.select_related('item__sku', 'item__shipment')[:15]))


@admin_only
def stock_csv(request):
    resp = HttpResponse(content_type='text/csv')
    resp['Content-Disposition'] = 'attachment; filename="fbp_stock.csv"'
    w = csv.writer(resp)
    w.writerow(['Platform', 'SKU', 'Product', 'Platform SKU', 'Product ID', 'Barcode', 'Sent', 'Sold', 'Lost', 'Returned', 'At platform', 'Warehouse'])
    for r in sv.stock_rows():
        l = r['l']
        w.writerow([l.get_platform_display(), l.sku.sku, l.sku.name, l.platform_sku, l.product_id, l.barcode,
                    r['sent'], r['sold'], r['lost'], r['returned'], r['at'], r['warehouse']])
    return resp


# ---------- shipments ----------
def _s(request, k, n=80):
    return (request.POST.get(k) or '').strip()[:n]


@admin_only
def shipment_new(request):
    """Simple 3-step screen: platform + product + boxes + date, then fill each box (AWB, IDs, qty, value)."""
    from decimal import Decimal, InvalidOperation
    from django.apps import apps as dj
    SKU = dj.get_model('sku_manager', 'JewelrySKU')
    errors = []
    init = {'platform': request.GET.get('platform', 'amazon'), 'sku': 0, 'date': timezone.localdate().isoformat(), 'boxes': [{}, {}][:1]}
    if request.method == 'POST':
        P = request.POST
        plat = P.get('platform')
        sku = SKU.objects.filter(pk=P.get('sku') or 0, is_listed=True).first()
        try:
            n = max(1, min(50, int(P.get('nboxes') or 1)))
        except ValueError:
            n = 1
        rows = []
        for i in range(1, n + 1):
            try:
                q = int(P.get('qty_%d' % i) or 0)
            except ValueError:
                q = 0
            try:
                val = Decimal(P.get('val_%d' % i) or 0)
            except InvalidOperation:
                val = Decimal(0)
            rows.append({'awb': _s(request, 'awb_%d' % i, 60), 'ref': _s(request, 'ref_%d' % i), 'fba': _s(request, 'fba_%d' % i),
                         'qty': q, 'val': str(val)})
        init = {'platform': plat, 'sku': sku.pk if sku else 0, 'date': P.get('date') or '', 'boxes': rows}
        if plat not in PLATFORM_NAME:
            errors.append('Choose a platform.')
        if not sku:
            errors.append('Choose a product.')
        for i, r in enumerate(rows, 1):
            if r['qty'] < 1:
                errors.append('Box %d: enter the quantity.' % i)
            if Decimal(r['val']) < 0:
                errors.append('Box %d: value cannot be negative.' % i)
        for key, label in (('awb', 'AWB number'), ('fba', 'FBA box ID')):
            seen = [r[key] for r in rows if r[key]]
            if len(seen) != len(set(seen)):
                errors.append('The same %s is used in two boxes.' % label)
        old = FBPBox.objects.exclude(shipment__status='cancelled')
        for r in rows:
            if r['awb'] and old.filter(awb=r['awb']).exists():
                errors.append('AWB %s is already saved in another shipment.' % r['awb'])
            if r['fba'] and old.filter(fba_box_id=r['fba']).exists():
                errors.append('FBA box ID %s is already saved in another shipment.' % r['fba'])
        date = None
        if P.get('date'):
            try:
                date = datetime.date.fromisoformat(P.get('date'))
            except ValueError:
                errors.append('Check the shipping date.')
        if not errors:
            with transaction.atomic():
                sh = FBPShipment.objects.create(
                    code=sv.next_code(plat), platform=plat, boxes=n, ship_date=date,
                    reference=next((r['ref'] for r in rows if r['ref']), ''))
                FBPShipmentItem.objects.create(shipment=sh, sku=sku, qty_sent=sum(r['qty'] for r in rows))
                for i, r in enumerate(rows, 1):
                    FBPBox.objects.create(shipment=sh, number=i, awb=r['awb'], shipment_ref=r['ref'], fba_box_id=r['fba'],
                                          qty=r['qty'], unit_value=Decimal(r['val']))
            if P.get('action') == 'print':
                return redirect(reverse('stickers_home') + '?type=fbp&pk=%d' % sh.pk)
            messages.success(request, 'Draft %s saved. When the boxes are ready press "Send & take stock".' % sh.code)
            return redirect('fbp_shipment', pk=sh.pk)
    skus = []
    lp = {}
    for l in FBPListing.objects.all():
        lp.setdefault(l.sku_id, {})[l.platform] = float(l.price)
    for s in SKU.objects.filter(is_listed=True).order_by('sku'):
        skus.append({'id': s.pk, 'sku': s.sku, 'name': s.name, 'stock': s.stock, 'price': float(s.selling_price or 0), 'lp': lp.get(s.pk, {})})
    return render(request, 'fbp/shipment_form.html', _ctx(request, 'new', skus=skus, init=init, errors=errors))


@admin_only
def shipment(request, pk):
    sh = get_object_or_404(FBPShipment.objects.prefetch_related('items__sku', 'items__movements', 'box_rows'), pk=pk)
    return render(request, 'fbp/shipment.html', _ctx(request, 'home', sh=sh, listings={
        l.sku_id: l for l in FBPListing.objects.filter(platform=sh.platform)}))


@admin_only
@require_POST
def shipment_action(request, pk):
    sh = get_object_or_404(FBPShipment, pk=pk)
    act = request.POST.get('do')
    try:
        if act == 'send':
            sv.send_shipment(sh)
            messages.success(request, 'Sent. Stock was taken from your batches.')
        elif act == 'cancel':
            sv.cancel_shipment(sh)
            messages.success(request, 'Cancelled. Stock was put back.' if sh.status == 'cancelled' else 'Cancelled.')
        elif act == 'receive':
            counts = {}
            for it in sh.items.all():
                v = request.POST.get('rc_%d' % it.pk)
                if v not in (None, ''):
                    counts[it.pk] = int(v)
            sv.receive_shipment(sh, counts)
            messages.success(request, 'Marked as received.')
        elif act == 'close' and sh.status in ('shipped', 'received'):
            sh.status = 'closed'
            sh.save()
            messages.success(request, 'Shipment closed.')
        elif act == 'meta':
            sh.destination = request.POST.get('destination', '')[:120]
            sh.reference = request.POST.get('reference', '')[:80]
            sh.carrier = request.POST.get('carrier', '')[:80]
            sh.tracking = request.POST.get('tracking', '')[:80]
            if sh.status == 'draft':
                sh.boxes = max(1, min(200, int(request.POST.get('boxes') or 1)))
            sh.notes = request.POST.get('notes', '')
            sh.save()
            messages.success(request, 'Details saved.')
        elif act == 'boxes':
            for b in sh.box_rows.all():
                b.awb = (request.POST.get('awb_%d' % b.pk) or '').strip()[:60]
                b.fba_box_id = (request.POST.get('fba_%d' % b.pk) or '').strip()[:80]
                b.save()
            messages.success(request, 'Box details saved.')
        elif act == 'delete' and sh.status in ('draft', 'cancelled'):
            sh.delete()
            messages.success(request, 'Deleted.')
            return redirect('fbp_home')
    except (sv.FBPError, ValueError) as e:
        messages.error(request, str(e))
    return redirect('fbp_shipment', pk=sh.pk)


@admin_only
def carton(request, code):
    """What the QR on a carton opens: the carton and everything in the shipment."""
    base = code.split('-B')[0]
    sh = get_object_or_404(FBPShipment.objects.prefetch_related('items__sku'), code=base)
    return render(request, 'fbp/carton.html', _ctx(request, 'home', sh=sh, code=code))
