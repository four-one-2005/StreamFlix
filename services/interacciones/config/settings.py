from common.base_settings import build_django_settings

globals().update(
    build_django_settings(
        service_title="StreamFlix - Microservicio de Interacciones",
        service_description="Gestiona favoritos, historial de visualizaciones y resumen personalizado por perfil.",
        url_prefix="/api/interacciones",
    )
)

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
