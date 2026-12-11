from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

urlpatterns = [
    path("api/interacciones/schema/", SpectacularAPIView.as_view(), name="interacciones-schema"),
    path(
        "api/interacciones/docs/",
        SpectacularSwaggerView.as_view(url_name="interacciones-schema"),
        name="interacciones-docs",
    ),
    path("api/interacciones/", include("api.urls")),
]
