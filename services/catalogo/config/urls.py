from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

urlpatterns = [
    path("api/catalogo/schema/", SpectacularAPIView.as_view(), name="catalogo-schema"),
    path(
        "api/catalogo/docs/",
        SpectacularSwaggerView.as_view(url_name="catalogo-schema"),
        name="catalogo-docs",
    ),
    path("api/catalogo/", include("api.urls")),
]
