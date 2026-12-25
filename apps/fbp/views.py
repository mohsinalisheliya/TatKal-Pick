"""FBP - Fulfilled by Platform (Amazon FBA, Flipkart, Meesho). Admin only."""
import csv
import json

from django.contrib import messages
from django.db.models import Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.decorators import role_required

from .forms import ListingForm
from .models import PLATFORM_NAME, PLATFORMS, FBPListing, FBPMovement, FBPShipment, FBPShipmentItem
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
    qs = FBPListing.objects.select_related('sku')
    if plat in PLATFORM_NAME:
        qs = qs.filter(platform=plat)
    return render(request, 'fbp/listings.html', _ctx(request, 'listings', items=qs, plat=plat))


@admin_only
def listing_edit(request, pk=None):
    obj = get_object_or_404(FBPListing, pk=pk) if pk else None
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
@admin_only
def shipment_new(request):
    from django.apps import apps as dj
    SKU = dj.get_model('sku_manager', 'JewelrySKU')
    if request.method == 'POST':
        plat = request.POST.get('platform')
        try:
            rows = json.loads(request.POST.get('items') or '[]')
        except ValueError:
            rows = []
        lines = {}
        for r in rows:
            try:
                sid, q = int(r['sku']), int(r['qty'])
            except (KeyError, TypeError, ValueError):
                continue
            if q > 0:
                lines[sid] = lines.get(sid, 0) + q
        if plat not in PLATFORM_NAME or not lines:
            messages.error(request, 'Choose a platform and add at least one product.')
        else:
            sh = FBPShipment.objects.create(
                code=sv.next_code(plat), platform=plat, destination=request.POST.get('destination', '')[:120],
                reference=request.POST.get('reference', '')[:80], carrier=request.POST.get('carrier', '')[:80],
                boxes=max(1, min(200, int(request.POST.get('boxes') or 1))), notes=request.POST.get('notes', ''))
            for sid, q in lines.items():
                FBPShipmentItem.objects.create(shipment=sh, sku_id=sid, qty_sent=q)
            messages.success(request, 'Draft %s created. Check it, then press "Send & take stock".' % sh.code)
            return redirect('fbp_shipment', pk=sh.pk)
    skus = [{'id': s.pk, 'sku': s.sku, 'name': s.name, 'stock': s.stock} for s in SKU.objects.order_by('sku')]
    pre = []
    for part in (request.GET.get('add') or '').split(','):
        if ':' in part:
            a, b = part.split(':', 1)
            if a.isdigit() and b.isdigit():
                pre.append({'sku': int(a), 'qty': int(b)})
    return render(request, 'fbp/shipment_form.html', _ctx(request, 'new', skus=skus, pre=pre,
                                                          plat=request.GET.get('platform', 'amazon')))


@admin_only
def shipment(request, pk):
    sh = get_object_or_404(FBPShipment.objects.prefetch_related('items__sku', 'items__movements'), pk=pk)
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
