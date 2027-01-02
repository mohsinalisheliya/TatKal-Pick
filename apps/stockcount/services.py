from django.apps import apps as dj_apps
from django.db import transaction

from .models import StockCount, StockCountLine


def products(box_ids=None, include_zero=True):
    K = dj_apps.get_model('sku_manager', 'JewelrySKU')
    qs = K.objects.filter(is_listed=True).select_related('storage_box').order_by('storage_box__name', 'sku')
    if box_ids:
        qs = qs.filter(storage_box_id__in=box_ids)
    if not include_zero:
        qs = qs.filter(stock__gt=0)
    return qs


@transaction.atomic
def start_count(name, box_ids, include_zero, other_label, notes=''):
    B = dj_apps.get_model('sku_manager', 'StorageBox')
    scope = 'All products'
    if box_ids:
        scope = 'Boxes: ' + ', '.join(B.objects.filter(pk__in=box_ids).values_list('name', flat=True))[:180]
    sc = StockCount.objects.create(name=name, other_label=other_label or 'Other', scope=scope, notes=notes)
    StockCountLine.objects.bulk_create([
        StockCountLine(count=sc, sku=p, sku_code=p.sku, name=p.name, box=p.storage_box.name if p.storage_box_id else '',
                       system_qty=p.stock, unit_cost=p.purchase_price or 0)
        for p in products(box_ids, include_zero)])
    return sc
