from django.urls import include, path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter(trailing_slash=False)
router.register("users", views.UserViewSet)
router.register("departments", views.DepartmentViewSet)

urlpatterns = [
    path("auth/me", views.MeView.as_view()),
    path("auth/login", views.LoginView.as_view()),
    path("auth/logout", views.LogoutView.as_view()),
    path("auth/forgot-password", views.ForgotPasswordView.as_view()),
    path("auth/set-password", views.SetPasswordView.as_view()),
    path("people", views.PeopleView.as_view()),
    path("", include(router.urls)),
]
