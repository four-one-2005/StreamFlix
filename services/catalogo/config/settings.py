from common.base_settings import build_django_settings

globals().update(
    build_django_settings(
        service_title="StreamFlix - Microservicio de Catálogo",
        service_description=(
            "Gestiona películas, series, temporadas, episodios, géneros y el endpoint "
            "agregador Home con Circuit Breaker y degradación elegante."
        ),
        url_prefix="/api/catalogo",
    )
)

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
