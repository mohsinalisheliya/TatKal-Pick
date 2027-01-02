"""Bills - save purchase / expense bills with PDF and image copies. Admin only."""
import csv
import datetime
from decimal import Decimal

from django.contrib import messages
from django.db.models import Q, Sum
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_POST

from accounts.decorators import role_required

from .forms import BillForm, check_files
from .models import Bill, BillFile

admin_only = role_required('admin')


def _filtered(request):
    qs = Bill.objects.select_related('sku', 'batch').prefetch_related('files')
    f = {k: request.GET.get(k, '') for k in ('kind', 'status', 'month', 'q')}
    if f['kind'] in dict(Bill.KINDS):
        qs = qs.filter(kind=f['kind'])
    if f['status'] in dict(Bill.STATUS):
        qs = qs.filter(status=f['status'])
    if len(f['month']) == 7 and f['month'][4] == '-':
        try:
            y, m = int(f['month'][:4]), int(f['month'][5:])
            qs = qs.filter(bill_date__year=y, bill_date__month=m)
        except ValueError:
            pass
    if f['q'].strip():
        q = f['q'].strip()
        qs = qs.filter(Q(party__icontains=q) | Q(bill_no__icontains=q) | Q(category__icontains=q) | Q(notes__icontains=q) | Q(sku__sku__icontains=q))
    return qs, f


@admin_only
def bill_list(request):
    qs, f = _filtered(request)
    tot = qs.aggregate(a=Sum('amount'), g=Sum('gst_amount'), p=Sum('paid_amount'))
    a, g, p = (tot['a'] or Decimal(0)), (tot['g'] or Decimal(0)), (tot['p'] or Decimal(0))
    return render(request, 'bills/list.html', {
        'active_page': 'bills', 'bills': qs[:300], 'f': f, 'kinds': Bill.KINDS, 'statuses': Bill.STATUS,
        'total': a, 'gst': g, 'due': max(a - p, 0), 'count': qs.count()})


def _save(request, obj=None):
    form = BillForm(request.POST or None, instance=obj)
    errs = []
    if request.method == 'POST':
        good, errs = check_files(request.FILES.getlist('files'))
        if form.is_valid() and not errs:
            bill = form.save()
            for f, ext in good:
                BillFile.objects.create(bill=bill, file=f, name=f.name[:200], size=f.size, is_image=ext != 'pdf')
            messages.success(request, 'Bill saved.')
            return None, redirect('bill_view', pk=bill.pk)
    return form, errs


@admin_only
def bill_add(request):
    form, errs = _save(request)
    if form is None:
        return errs
    if request.method == 'GET':
        form.initial.setdefault('bill_date', datetime.date.today())
    return render(request, 'bills/form.html', {'active_page': 'bills', 'form': form, 'errs': errs, 'obj': None})


@admin_only
def bill_edit(request, pk):
    obj = get_object_or_404(Bill, pk=pk)
    form, errs = _save(request, obj)
    if form is None:
        return errs
    return render(request, 'bills/form.html', {'active_page': 'bills', 'form': form, 'errs': errs, 'obj': obj})


@admin_only
def bill_view(request, pk):
    obj = get_object_or_404(Bill.objects.select_related('sku', 'batch').prefetch_related('files'), pk=pk)
    return render(request, 'bills/view.html', {'active_page': 'bills', 'b': obj})


@admin_only
@require_POST
def bill_delete(request, pk):
    obj = get_object_or_404(Bill, pk=pk)
    for f in obj.files.all():
        f.delete()
    obj.delete()
    messages.success(request, 'Bill deleted.')
    return redirect('bill_list')


@admin_only
@require_POST
def bill_paid(request, pk):
    obj = get_object_or_404(Bill, pk=pk)
    obj.status, obj.paid_amount, obj.paid_on = 'paid', obj.amount, timezone.localdate()
    obj.save()
    messages.success(request, 'Marked as paid.')
    return redirect(request.POST.get('next') or 'bill_list')


@admin_only
@require_POST
def file_delete(request, pk):
    f = get_object_or_404(BillFile, pk=pk)
    bill = f.bill_id
    f.delete()
    messages.success(request, 'File removed.')
    return redirect('bill_edit', pk=bill)


@admin_only
@require_POST
def file_add(request, pk):
    bill = get_object_or_404(Bill, pk=pk)
    good, errs = check_files(request.FILES.getlist('files'))
    for e in errs:
        messages.error(request, e)
    for f, ext in good:
        BillFile.objects.create(bill=bill, file=f, name=f.name[:200], size=f.size, is_image=ext != 'pdf')
    if good:
        messages.success(request, '%d file(s) added.' % len(good))
    return redirect('bill_view', pk=bill.pk)


@admin_only
@xframe_options_sameorigin
def file_open(request, pk):
    """Shows or downloads a bill file (only logged-in admins; files are not public)."""
    f = get_object_or_404(BillFile, pk=pk)
    try:
        fh = f.file.open('rb')
    except (FileNotFoundError, ValueError):
        raise Http404('File missing')
    resp = FileResponse(fh, as_attachment=request.GET.get('dl') == '1', filename=f.name)
    ext = f.name.rsplit('.', 1)[-1].lower()
    resp['Content-Type'] = {'pdf': 'application/pdf', 'png': 'image/png', 'webp': 'image/webp'}.get(ext, 'image/jpeg')
    resp['X-Content-Type-Options'] = 'nosniff'
    return resp


@admin_only
def batches_for(request):
    """Used by the form: batches of one product."""
    from django.apps import apps as dj
    B = dj.get_model('sku_manager', 'StockBatch')
    sid = request.GET.get('sku', '')
    rows = B.objects.filter(sku_id=sid, sku__is_listed=True).order_by('-created_at')[:50] if sid.isdigit() else []
    return JsonResponse({'batches': [{'id': b.pk, 'name': b.batch_no} for b in rows]})


@admin_only
def bill_csv(request):
    qs, _ = _filtered(request)
    resp = HttpResponse(content_type='text/csv')
    resp['Content-Disposition'] = 'attachment; filename="bills.csv"'
    w = csv.writer(resp)
    w.writerow(['Date', 'Type', 'Supplier / shop', 'Bill no', 'Category', 'Amount', 'GST', 'Status', 'Paid', 'Due', 'Product', 'Batch', 'Files'])
    for b in qs:
        w.writerow([b.bill_date, b.get_kind_display(), b.party, b.bill_no, b.category, b.amount, b.gst_amount, b.get_status_display(),
                    b.paid_amount, b.due, b.sku.sku if b.sku else '', b.batch.batch_no if b.batch else '', b.files.count()])
    return resp


@admin_only
@require_POST
def bill_extract(request):
    """Reads an uploaded bill (PDF / photo) and returns the details it finds, to fill the form."""
    from . import extract as ex
    f = request.FILES.get('file')
    if not f:
        return JsonResponse({'error': 'No file.'}, status=400)
    good, errs = check_files([f])
    if errs:
        return JsonResponse({'error': errs[0]}, status=400)
    try:
        res = ex.extract(f.read(), good[0][1])
    except ex.ReadError as e:
        return JsonResponse({'error': str(e)}, status=422)
    except Exception:
        return JsonResponse({'error': 'Could not read this file.'}, status=422)
    return JsonResponse(res)
