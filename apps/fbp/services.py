"""FBP stock rules: take from your batches when a shipment is sent, track units at the platform."""
from django.apps import apps as dj_apps
from django.db import transaction
from django.utils import timezone

from .models import PLATFORM_CODE, FBPListing, FBPMovement, FBPShipment, FBPShipmentItem


class FBPError(Exception):
    pass


def _batch_model():
    return dj_apps.get_model('sku_manager', 'StockBatch')


def next_code(platform):
    prefix = 'FBP-%s-' % PLATFORM_CODE.get(platform, 'XXX')
    n = 0
    for c in FBPShipment.objects.filter(code__startswith=prefix).values_list('code', flat=True):
        try:
            n = max(n, int(c[len(prefix):]))
        except ValueError:
            pass
    return '%s%04d' % (prefix, n + 1)


@transaction.atomic
def send_shipment(sh):
    """Draft -> Sent. Takes the units out of your batches, oldest batch first."""
    if sh.status != 'draft':
        raise FBPError('Only a draft shipment can be sent.')
    items = list(sh.items.select_related('sku'))
    if not items:
        raise FBPError('Add at least one product first.')
    Batch = _batch_model()
    for it in items:
        batches = list(Batch.objects.select_for_update().filter(
            sku=it.sku, status='active', sales_enabled=True, quantity__gt=0).order_by('created_at', 'pk'))
        have = sum(b.quantity for b in batches)
        if have < it.qty_sent:
            raise FBPError('Not enough stock for %s: %d available, %d needed.' % (it.sku.sku, have, it.qty_sent))
        need, alloc = it.qty_sent, []
        for b in batches:
            take = min(b.quantity, need)
            b.quantity -= take
            need -= take
            if b.quantity == 0:
                b.status, b.finished_at = 'disabled', timezone.now()
            b.save()
            alloc.append({'batch': b.pk, 'qty': take})
            if need == 0:
                break
        it.allocations = alloc
        it.save(update_fields=['allocations'])
        it.sku.sync_stock_from_batches()
    sh.status, sh.shipped_at = 'shipped', timezone.now()
    sh.save()


def _give_back(item, qty):
    """Put units back into the warehouse (the batches they came from, else the newest batch)."""
    Batch = _batch_model()
    order = [a['batch'] for a in item.allocations] or []
    batch = None
    for pk in order:
        batch = Batch.objects.filter(pk=pk).first()
        if batch:
            break
    batch = batch or Batch.objects.filter(sku=item.sku).order_by('-created_at').first()
    if batch is None:
        raise FBPError('%s has no batch to put the units back into. Add a batch first.' % item.sku.sku)
    batch.quantity += qty
    batch.status, batch.finished_at = 'active', None
    batch.save()
    item.sku.sync_stock_from_batches()


@transaction.atomic
def cancel_shipment(sh):
    if sh.status == 'draft':
        sh.status = 'cancelled'
        sh.save()
        return
    if sh.status != 'shipped':
        raise FBPError('This shipment cannot be cancelled any more.')
    items = list(sh.items.select_related('sku'))
    if any(i.sold or i.lost or i.returned for i in items):
        raise FBPError('Some units are already sold, lost or returned. Use Close instead.')
    Batch = _batch_model()
    for it in items:
        for a in it.allocations:
            b = Batch.objects.select_for_update().filter(pk=a['batch']).first()
            if b:
                b.quantity += a['qty']
                b.status, b.finished_at = 'active', None
                b.save()
        it.sku.sync_stock_from_batches()
    sh.status = 'cancelled'
    sh.save()


@transaction.atomic
def receive_shipment(sh, counts):
    """counts = {item_id: counted_qty}. Short counts are shown as 'short'."""
    if sh.status != 'shipped':
        raise FBPError('Only a sent shipment can be marked received.')
    for it in sh.items.all():
        q = counts.get(it.pk)
        it.qty_received = it.qty_sent if q is None else max(0, int(q))
        it.save(update_fields=['qty_received'])
    sh.status, sh.received_at = 'received', timezone.now()
    sh.save()


@transaction.atomic
def record_movement(sku_id, platform, kind, qty, note=''):
    """Sold / lost / returned units of one product at one platform. Uses the oldest shipments first."""
    if qty <= 0:
        raise FBPError('Quantity must be 1 or more.')
    items = list(FBPShipmentItem.objects.select_for_update().select_related('shipment', 'sku').filter(
        sku_id=sku_id, shipment__platform=platform, shipment__status__in=('shipped', 'received')
    ).order_by('shipment__created_at', 'pk'))
    left = sum(i.at_platform for i in items)
    if left < qty:
        raise FBPError('Only %d unit(s) are at the platform for this product.' % left)
    need = qty
    for it in items:
        take = min(it.at_platform, need)
        if take <= 0:
            continue
        setattr(it, kind, getattr(it, kind) + take)
        it.save(update_fields=[kind])
        FBPMovement.objects.create(item=it, kind=kind, qty=take, note=note[:200])
        if kind == 'returned':
            _give_back(it, take)
        need -= take
        if need == 0:
            break


def stock_rows(platform=None):
    """One row per listing: how many units are at the platform, plus warnings."""
    qs = FBPListing.objects.select_related('sku').filter(is_active=True, sku__is_listed=True)
    if platform:
        qs = qs.filter(platform=platform)
    rows = []
    for l in qs:
        items = FBPShipmentItem.objects.filter(
            sku=l.sku, shipment__platform=l.platform, shipment__status__in=('shipped', 'received'))
        sent = sold = lost = ret = at = 0
        for i in items.select_related('shipment'):
            sent += i.qty_sent
            sold += i.sold
            lost += i.lost
            ret += i.returned
            at += i.at_platform
        wh = l.sku.stock
        low = at <= l.reorder_level
        rows.append({'l': l, 'sent': sent, 'sold': sold, 'lost': lost, 'returned': ret, 'at': at,
                     'warehouse': wh, 'low': low, 'suggest': min(wh, max(l.reorder_level * 2 - at, 0)) if low else 0})
    return rows
