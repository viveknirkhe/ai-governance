from django.urls import path

from . import views

urlpatterns = [
    path("register", views.RegisterView.as_view()),
    path("register/<int:pk>/scan", views.ScanNowView.as_view()),
]
