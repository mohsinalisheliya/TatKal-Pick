from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_GET

from accounts.decorators import role_required

from .system import collect_system_snapshot

master_only = role_required('master')


@master_only
@require_GET
def system_page(request):
    return render(request, 'masteradmin/system.html', {'tab': 'system'})


@master_only
@require_GET
def system_data(request):
    return JsonResponse(collect_system_snapshot())


@master_only
@require_GET
def system_report(request):
    response = JsonResponse(collect_system_snapshot(), json_dumps_params={'indent': 2})
    filename = timezone.localtime().strftime('tatkal-system-report-%Y%m%d-%H%M%S.json')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response
