from django.urls import include, path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter(trailing_slash=False)
router.register("categories", views.CategoryViewSet)
router.register("applications", views.ApplicationViewSet)
router.register("ai-vendors", views.AIVendorViewSet)
router.register("ai-models", views.AIModelViewSet)
router.register("proposals", views.ProposalViewSet, basename="proposal")

urlpatterns = [
    path("my-actions", views.MyActionsView.as_view()),
    path("", include(router.urls)),
]
