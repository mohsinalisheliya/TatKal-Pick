"""Stock Count - count what is really on the shelf (good / damaged / other), compare with the system, print sheets. Admin only."""
import csv
import datetime

from django.apps import apps as dj_apps
from django.contrib import messages
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.decorators import role_required

from . import services as sv
from .models import StockCount, StockCountLine

admin_only = role_required('admin')


def _boxes():
    return dj_apps.get_model('sku_manager', 'StorageBox').objects.order_by('name')


def _ids(request, key='boxes'):
    return [int(i) for i in request.GET.getlist(key) + request.POST.getlist(key) if str(i).isdigit()]


@admin_only
def count_list(request):
    rows = []
    for c in StockCount.objects.all()[:50]:
        rows.append({'c': c, 't': c.totals()})
    return render(request, 'stockcount/list.html', {'active_page': 'stockcount', 'rows': rows, 'boxes': _boxes()})


@admin_only
@require_POST
def count_new(request):
    name = (request.POST.get('name') or '').strip() or 'Stock count %s' % datetime.date.today().strftime('%d %b %Y')
    sc = sv.start_count(name[:120], _ids(request), bool(request.POST.get('include_zero')),
                        (request.POST.get('other_label') or 'Other').strip()[:30])
    if not sc.lines.exists():
        sc.delete()
        messages.error(request, 'No products found for that choice.')
        return redirect('count_list')
    return redirect('count_sheet', pk=sc.pk)


@admin_only
def count_sheet(request, pk):
    sc = get_object_or_404(StockCount, pk=pk)
    flt = request.GET.get('show', '')
    lines = list(sc.lines.all())
    if flt == 'pending':
        lines = [l for l in lines if not l.counted]
    elif flt == 'diff':
        lines = [l for l in lines if l.counted and l.diff]
    return render(request, 'stockcount/sheet.html', {'active_page': 'stockcount', 'c': sc, 't': sc.totals(), 'lines': lines, 'show': flt})


def _int(v):
    try:
        return max(0, min(1000000, int(v)))
    except (TypeError, ValueError):
        return 0


@admin_only
@require_POST
def line_save(request, pk):
    l = get_object_or_404(StockCountLine.objects.select_related('count'), pk=pk)
    if l.count.status != 'open':
        return JsonResponse({'error': 'This count is finished.'}, status=400)
    p = request.POST
    l.good, l.damaged, l.other = _int(p.get('good')), _int(p.get('damaged')), _int(p.get('other'))
    l.note = (p.get('note') or '')[:200]
    l.counted = p.get('counted') != '0'
    l.save()
    t = l.count.totals()
    return JsonResponse({'ok': True, 'total': l.total, 'diff': l.diff, 'counted': l.counted,
                         't': {k: (float(v) if k.startswith('value') else v) for k, v in t.items()}})


@admin_only
@require_POST
def count_action(request, pk):
    sc = get_object_or_404(StockCount, pk=pk)
    do = request.POST.get('do')
    if do == 'finish':
        sc.status, sc.finished_at = 'done', timezone.now()
        sc.save()
        messages.success(request, 'Count finished.')
    elif do == 'reopen':
        sc.status, sc.finished_at = 'open', None
        sc.save()
    elif do == 'delete':
        sc.delete()
        messages.success(request, 'Count deleted.')
        return redirect('count_list')
    elif do == 'mark_rest_zero' and sc.status == 'open':
        n = sc.lines.filter(counted=False).update(counted=True)
        messages.success(request, '%d untouched products marked as counted with 0.' % n)
    return redirect('count_sheet', pk=sc.pk)


def _rows_for_session(sc, box):
    qs = sc.lines.all()
    if box:
        qs = qs.filter(box=box)
    return [{'box': l.box, 'sku': l.sku_code, 'name': l.name, 'system': l.system_qty, 'good': l.good, 'damaged': l.damaged,
             'other': l.other, 'total': l.total, 'note': l.note, 'counted': l.counted} for l in qs]


def _rows_live(box_ids):
    return [{'box': p.storage_box.name if p.storage_box_id else '', 'sku': p.sku, 'name': p.name, 'system': p.stock, 'good': 0,
             'damaged': 0, 'other': 0, 'total': 0, 'note': '', 'counted': False} for p in sv.products(box_ids, True)]


def _print(request, rows, title, other_label, pk=None):
    g = request.GET
    with_data = g.get('data', '1') == '1'            # show the system quantity column
    filled = g.get('filled', '0') == '1' and pk is not None     # show the counted numbers
    group = g.get('group', '1') == '1'
    notes = g.get('notes', '1') == '1'
    blank_rows = max(0, min(40, int(g['blank']))) if g.get('blank', '').isdigit() else 0
    land = g.get('orient') == 'landscape'
    groups, cur = [], None
    for r in rows:
        key = r['box'] if group else ''
        if cur is None or cur['box'] != key:
            cur = {'box': key, 'rows': []}
            groups.append(cur)
        cur['rows'].append(r)
    tot = {k: sum(r[k] for r in rows) for k in ('system', 'good', 'damaged', 'other', 'total')}
    return render(request, 'stockcount/print.html', {
        'title': title, 'groups': groups, 'with_data': with_data, 'filled': filled, 'group': group, 'notes': notes,
        'blank_rows': range(blank_rows), 'blank_n': blank_rows, 'land': land, 'tot': tot, 'other_label': other_label,
        'date': datetime.date.today(), 'pk': pk, 'boxes': _boxes(), 'sel': _ids(request, 'boxes'), 'count': len(rows),
        'can_fill': pk is not None})


@admin_only
def print_count(request, pk):
    sc = get_object_or_404(StockCount, pk=pk)
    return _print(request, _rows_for_session(sc, request.GET.get('box', '')), sc.name, sc.other_label, pk)


@admin_only
def print_blank(request):
    """A sheet from today's products (no count needed): blank to write on, with or without the system quantity."""
    ids = _ids(request)
    return _print(request, _rows_live(ids), 'Stock count sheet', 'Other')


@admin_only
def count_csv(request, pk):
    sc = get_object_or_404(StockCount, pk=pk)
    resp = HttpResponse(content_type='text/csv')
    resp['Content-Disposition'] = 'attachment; filename="stock_count_%d.csv"' % sc.pk
    w = csv.writer(resp)
    w.writerow(['Box', 'SKU', 'Product', 'System qty', 'Good', 'Damaged', sc.other_label, 'Counted total', 'Difference', 'Counted?', 'Unit cost', 'Note'])
    for l in sc.lines.all():
        w.writerow([l.box, l.sku_code, l.name, l.system_qty, l.good, l.damaged, l.other, l.total, l.diff if l.counted else '',
                    'yes' if l.counted else 'no', l.unit_cost, l.note])
    return resp
