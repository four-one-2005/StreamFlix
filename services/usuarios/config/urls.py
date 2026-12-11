from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

urlpatterns = [
    path("api/usuarios/schema/", SpectacularAPIView.as_view(), name="usuarios-schema"),
    path(
        "api/usuarios/docs/",
        SpectacularSwaggerView.as_view(url_name="usuarios-schema"),
        name="usuarios-docs",
    ),
    path("api/usuarios/", include("api.urls")),
]
