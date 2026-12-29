from django.urls import include, path

from tenancies.views import home

urlpatterns = [
    path("", home, name="home"),
    path("accounts/", include("accounts.urls")),
    path("", include("tenancies.urls")),
    path("", include("inspections.urls")),
    path("", include("audit.urls")),
    path("", include("settlement.urls")),
]
