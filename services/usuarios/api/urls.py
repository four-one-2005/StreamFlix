from django.urls import path

from .views import (
    HealthView,
    PerfilDetailView,
    PerfilListCreateView,
    PlanListCreateView,
    UsuarioDetailView,
    UsuarioListCreateView,
)

urlpatterns = [
    path("health/", HealthView.as_view(), name="usuarios-health"),
    path("planes/", PlanListCreateView.as_view(), name="planes-list-create"),
    path("usuarios/", UsuarioListCreateView.as_view(), name="usuarios-list-create"),
    path("usuarios/<int:pk>/", UsuarioDetailView.as_view(), name="usuarios-detail"),
    path("perfiles/", PerfilListCreateView.as_view(), name="perfiles-list-create"),
    path("perfiles/<int:pk>/", PerfilDetailView.as_view(), name="perfiles-detail"),
]
