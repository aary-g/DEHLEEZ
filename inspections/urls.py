from django.urls import path

from . import views

urlpatterns = [
    path("tenancies/<uuid:tenancy_id>/move-out/", views.move_out_start, name="move-out-start"),
    path("inspections/<uuid:inspection_id>/", views.inspection_detail, name="inspection-detail"),
    path("inspections/<uuid:inspection_id>/items/", views.item_create, name="item-create"),
    path("items/<uuid:item_id>/", views.item_update, name="item-update"),
    path("items/<uuid:item_id>/delete/", views.item_delete, name="item-delete"),
    path("items/<uuid:item_id>/photos/", views.photo_create, name="photo-create"),
    path("photos/<uuid:photo_id>/", views.photo_file, name="photo-file"),
    path("photos/<uuid:photo_id>/delete/", views.photo_delete, name="photo-delete"),
    path(
        "inspections/<uuid:inspection_id>/submit/",
        views.inspection_submit,
        name="inspection-submit",
    ),
    path(
        "inspections/<uuid:inspection_id>/reopen/",
        views.inspection_reopen,
        name="inspection-reopen",
    ),
    path("inspections/<uuid:inspection_id>/sign/", views.inspection_sign, name="inspection-sign"),
    path("items/<uuid:item_id>/dispute/", views.dispute_create, name="dispute-create"),
    path("disputes/<int:dispute_id>/resolve/", views.dispute_resolve, name="dispute-resolve"),
    path("items/<uuid:item_id>/corrections/", views.correction_create, name="correction-create"),
]
