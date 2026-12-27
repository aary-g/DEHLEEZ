from django.urls import path

from . import views

urlpatterns = [
    path("tenancies/<uuid:tenancy_id>/history/", views.history, name="tenancy-history"),
    path("tenancies/<uuid:tenancy_id>/verify/", views.verify, name="tenancy-verify"),
]
