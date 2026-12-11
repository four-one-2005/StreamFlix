from django.urls import path

from .views import (
    FavoritoDeleteView,
    FavoritoListCreateView,
    HealthView,
    PerfilResumenView,
    VisualizacionListCreateView,
)

urlpatterns = [
    path("health/", HealthView.as_view(), name="interacciones-health"),
    path("favoritos/", FavoritoListCreateView.as_view(), name="favoritos-list-create"),
    path("favoritos/<int:pk>/", FavoritoDeleteView.as_view(), name="favoritos-delete"),
    path("visualizaciones/", VisualizacionListCreateView.as_view(), name="visualizaciones-list-create"),
    path("perfiles/<int:perfil_id>/resumen/", PerfilResumenView.as_view(), name="perfil-resumen"),
]
