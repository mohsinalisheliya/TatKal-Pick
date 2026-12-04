"""Master admin -> System monitor (live CPU / RAM / GPU / storage / temperature)."""
import json
from datetime import datetime

from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache

from accounts.decorators import role_required

from . import system

master_only = role_required('master')


@master_only
def system_page(request):
    return render(request, 'masteradmin/system.html', {'tab': 'system', 'has_psutil': system.psutil is not None})


@master_only
@never_cache
def system_data(request):
    return JsonResponse(system.snapshot(heavy=request.GET.get('heavy') == '1'))


@master_only
@never_cache
def system_report(request):
    """Download the current readings as a JSON file (handy to send to whoever fixes the server)."""
    body = json.dumps(system.snapshot(heavy=True), indent=2, default=str)
    resp = HttpResponse(body, content_type='application/json')
    resp['Content-Disposition'] = f'attachment; filename="system-report-{datetime.now():%Y%m%d-%H%M}.json"'
    return resp
