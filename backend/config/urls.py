from django.urls import include, path

urlpatterns = [
    path("api/", include("accounts.urls")),
    path("api/", include("audit.urls")),
    path("api/", include("proposals.urls")),
    path("api/", include("trustbar.urls")),
    path("api/", include("airegister.urls")),
]
