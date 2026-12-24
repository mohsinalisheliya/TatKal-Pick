"""Sticker Print - design any size of sticker with text / images / lines and print it (Admin only)."""
import json
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_POST

from accounts.decorators import role_required

from django.http import HttpResponse

from .labels import build_job, logo_url, reset_design
from .models import PrintProfile, StickerDesign

admin_only = role_required('admin')
MAX_ELEMENTS = 60
MAX_BYTES = 12 * 1024 * 1024          # one design, images included


def _num(v, lo, hi, default):
    try:
        n = Decimal(str(v))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal(str(default))
    return max(Decimal(str(lo)), min(Decimal(str(hi)), n))


def _apply(d, data):
    d.name = (str(data.get('name') or 'Untitled sticker').strip() or 'Untitled sticker')[:120]
    d.width_mm = _num(data.get('w'), 5, 300, 50)
    d.height_mm = _num(data.get('h'), 5, 400, 25)
    d.cols = int(_num(data.get('cols'), 1, 8, 1))
    d.gap_mm = _num(data.get('gap'), 0, 30, 0)
    els = data.get('els')
    d.elements = els if isinstance(els, list) else []
    d.elements = d.elements[:MAX_ELEMENTS]


@admin_only
def sticker_home(request):
    job = build_job(request)                      # creates the ready-made label design on first use
    designs = [d.as_dict() for d in StickerDesign.objects.all()]
    return render(request, 'stickers/designer.html', {'designs': designs, 'profiles': [p.as_dict() for p in PrintProfile.objects.all()], 'job': job, 'active_page': 'stickers'})


@admin_only
@require_POST
def design_save(request):
    if len(request.body) > MAX_BYTES:
        return JsonResponse({'error': 'This sticker is too large. Use smaller images.'}, status=413)
    try:
        data = json.loads(request.body)
    except ValueError:
        return JsonResponse({'error': 'Bad data.'}, status=400)
    d = StickerDesign.objects.filter(pk=data.get('id')).first() if data.get('id') else None
    d = d or StickerDesign()
    _apply(d, data)
    d.save()
    return JsonResponse({'ok': True, 'design': d.as_dict()})


@admin_only
@require_POST
def design_delete(request):
    try:
        pk = json.loads(request.body).get('id')
    except ValueError:
        pk = None
    StickerDesign.objects.filter(pk=pk).delete()
    return JsonResponse({'ok': True})


@admin_only
@require_POST
def design_examples(request):
    """Adds the Velfira examples (MRP label, review stickers, thank-you card) if they are not there yet."""
    items = json.loads((Path(__file__).parent / 'examples.json').read_text(encoding='utf-8'))
    have = set(StickerDesign.objects.values_list('name', flat=True))
    for it in items:
        if it['name'] in have:
            continue
        d = StickerDesign()
        _apply(d, {'name': it['name'], 'w': it['width_mm'], 'h': it['height_mm'], 'cols': it['cols'],
                   'gap': it['gap_mm'], 'els': it['elements']})
        d.save()
    return JsonResponse({'ok': True, 'designs': [d.as_dict() for d in StickerDesign.objects.all()]})


def _size(data):
    q = Decimal('0.01')
    return _num(data.get('w'), 5, 300, 50).quantize(q), _num(data.get('h'), 5, 400, 25).quantize(q)


@admin_only
@require_POST
def profile_save(request):
    try:
        data = json.loads(request.body)
    except ValueError:
        return JsonResponse({'error': 'Bad data.'}, status=400)
    w, h = _size(data)
    raw = data.get('s') if isinstance(data.get('s'), dict) else {}
    s = {str(k)[:20]: v for k, v in list(raw.items())[:40] if v is None or isinstance(v, (str, int, float, bool))}
    p, _ = PrintProfile.objects.update_or_create(
        width_mm=w, height_mm=h, defaults={'mode': 'a4' if data.get('mode') == 'a4' else 'roll', 'settings': s})
    return JsonResponse({'ok': True, 'profile': p.as_dict()})


@admin_only
@require_POST
def profile_delete(request):
    try:
        data = json.loads(request.body)
    except ValueError:
        return JsonResponse({'error': 'Bad data.'}, status=400)
    w, h = _size(data)
    PrintProfile.objects.filter(width_mm=w, height_mm=h).delete()
    return JsonResponse({'ok': True})


@admin_only
def qr_png(request):
    """QR picture for the QR part:  /stickers/qr/?d=text"""
    import io
    import qrcode
    text = (request.GET.get('d') or '')[:500]
    qr = qrcode.QRCode(box_size=10, border=1, error_correction=qrcode.constants.ERROR_CORRECT_L)
    qr.add_data(text)
    qr.make(fit=True)
    buf = io.BytesIO()
    qr.make_image(fill_color='black', back_color='white').save(buf, format='PNG')
    resp = HttpResponse(buf.getvalue(), content_type='image/png')
    resp['Cache-Control'] = 'private, max-age=86400'
    return resp


@admin_only
@require_POST
def design_reset(request):
    """Puts a ready-made label (product / storage box) back to its original layout."""
    try:
        pk = json.loads(request.body).get('id')
    except ValueError:
        pk = None
    d = StickerDesign.objects.filter(pk=pk).first()
    if not d or not d.kind:
        return JsonResponse({'error': 'This is not a ready-made label.'}, status=400)
    reset_design(d, logo_url(request))
    return JsonResponse({'ok': True, 'design': d.as_dict()})
