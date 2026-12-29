from django.urls import path

from . import views

urlpatterns = [
    path("demo/", views.demo_start, name="demo-start"),
    path("demo/switch/", views.demo_switch, name="demo-switch"),
]
