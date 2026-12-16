from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/", include("accounts.urls")),
    path("api/v1/", include("teams.urls")),
    path("api/v1/", include("players.urls")),
    path("api/v1/", include("assessments.urls")),
    path("api/v1/", include("parent_access.urls")),
    path("api/v1/", include("privacy.urls")),
    path("api/v1/schema/", SpectacularAPIView.as_view(), name="schema"),
]

# Register after all route modules are loaded; runtime behavior remains in views.
from core.schema import install

install()
