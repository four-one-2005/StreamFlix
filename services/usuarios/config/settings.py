from common.base_settings import build_django_settings

globals().update(
    build_django_settings(
        service_title="StreamFlix - Microservicio de Usuarios",
        service_description="Gestiona planes de suscripción, usuarios y perfiles de StreamFlix.",
        url_prefix="/api/usuarios",
    )
)

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
