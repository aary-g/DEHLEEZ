from django.urls import path

from . import views

urlpatterns = [
    path("tenancies/new/", views.tenancy_create, name="tenancy-create"),
    path("tenancies/<uuid:tenancy_id>/", views.tenancy_detail, name="tenancy-detail"),
    path("tenancies/<uuid:tenancy_id>/invite/", views.invitation_create, name="invitation-create"),
    path("invite/<str:token>/", views.invitation_accept, name="invitation-accept"),
]
