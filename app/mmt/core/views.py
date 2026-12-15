from pathlib import Path

from django.contrib.admin.views.decorators import staff_member_required
from django.http import HttpResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET, require_safe

from mmt.core.models import Notice

BASE_DIR = Path(__file__).resolve().parent.parent


@require_GET
def welcome(request):
    user = request.user
    if user.is_authenticated:
        project_count = user.projects.count()
    else:
        project_count = 0

    notice = Notice.objects.filter(is_active=True).first()

    context = {'project_count': project_count, 'notice': notice}
    return render(request, 'core/welcome.html', context)


@require_safe
def health(request):
    """Report that the app answers requests, without querying the database."""
    return HttpResponse(status=204)


@staff_member_required
def trigger_error(request):
    raise Exception('Sentry test error')
