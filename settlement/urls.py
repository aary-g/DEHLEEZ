from django.urls import path

from . import views

urlpatterns = [
    path("tenancies/<uuid:tenancy_id>/comparison/", views.comparison, name="tenancy-comparison"),
    path("tenancies/<uuid:tenancy_id>/report/", views.report, name="tenancy-report"),
    path("items/<uuid:item_id>/deductions/", views.deduction_create, name="deduction-create"),
    path("deductions/<int:deduction_id>/accept/", views.deduction_accept, name="deduction-accept"),
    path(
        "deductions/<int:deduction_id>/dispute/", views.deduction_dispute, name="deduction-dispute"
    ),
    path(
        "deductions/<int:deduction_id>/withdraw/",
        views.deduction_withdraw,
        name="deduction-withdraw",
    ),
]
