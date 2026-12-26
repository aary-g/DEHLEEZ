from django.urls import path

from . import views

urlpatterns = [
    path("inspections/<uuid:inspection_id>/", views.inspection_detail, name="inspection-detail"),
    path("inspections/<uuid:inspection_id>/items/", views.item_create, name="item-create"),
    path("items/<uuid:item_id>/", views.item_update, name="item-update"),
    path("items/<uuid:item_id>/delete/", views.item_delete, name="item-delete"),
    path("items/<uuid:item_id>/photos/", views.photo_create, name="photo-create"),
    path("photos/<uuid:photo_id>/", views.photo_file, name="photo-file"),
    path("photos/<uuid:photo_id>/delete/", views.photo_delete, name="photo-delete"),
]
