from django.urls import path

from .views import (
    GeneroListCreateView,
    HealthView,
    HomePerfilView,
    PeliculaDetailView,
    PeliculaListCreateView,
    SerieDetailView,
    SerieListCreateView,
    SerieTemporadasView,
    TemporadaEpisodiosView,
)

urlpatterns = [
    path("health/", HealthView.as_view(), name="catalogo-health"),
    path("generos/", GeneroListCreateView.as_view(), name="generos-list-create"),
    path("peliculas/", PeliculaListCreateView.as_view(), name="peliculas-list-create"),
    path("peliculas/<int:pk>/", PeliculaDetailView.as_view(), name="peliculas-detail"),
    path("series/", SerieListCreateView.as_view(), name="series-list-create"),
    path("series/<int:pk>/", SerieDetailView.as_view(), name="series-detail"),
    path("series/<int:serie_id>/temporadas/", SerieTemporadasView.as_view(), name="serie-temporadas"),
    path("temporadas/<int:temporada_id>/episodios/", TemporadaEpisodiosView.as_view(), name="temporada-episodios"),
    path("home/<int:perfil_id>/", HomePerfilView.as_view(), name="catalogo-home"),
]
