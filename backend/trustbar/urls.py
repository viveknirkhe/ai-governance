from django.urls import include, path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter(trailing_slash=False)
router.register("trust-bar/controls", views.TrustControlViewSet)

urlpatterns = [
    path("trust-bar", views.TrustBarView.as_view()),
    path("trust-bar/versions/<int:number>", views.VersionView.as_view()),
    path("trust-bar/publish", views.PublishView.as_view()),
    path("trust-bar/defaults", views.DefaultControlsView.as_view()),
    path("", include(router.urls)),
]
