from django.contrib.auth.decorators import login_not_required
from django.http import HttpResponse
from django.urls import include, path

from tenancies.views import home


@login_not_required
def healthz(request):
    """Tell the host that the server is up."""
    return HttpResponse("ok", content_type="text/plain")


urlpatterns = [
    path("healthz", healthz, name="healthz"),
    path("", home, name="home"),
    path("accounts/", include("accounts.urls")),
    path("", include("tenancies.urls")),
    path("", include("inspections.urls")),
    path("", include("audit.urls")),
    path("", include("settlement.urls")),
    path("", include("demo.urls")),
]
