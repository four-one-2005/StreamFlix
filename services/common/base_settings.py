"""
Configuración base compartida para los 3 microservicios Django de StreamFlix.
No activa tablas internas de Django (auth/admin/sessions) para respetar 100% bd_clonNetflix.txt.
"""

import os


def build_django_settings(service_title: str, service_description: str, url_prefix: str) -> dict:
    db_name = os.environ.get("POSTGRES_DB", "streamflix")
    db_user = os.environ.get("POSTGRES_USER", "streamflix_admin")
    db_password = os.environ.get("POSTGRES_PASSWORD", "streamflix_secret_pass")
    primary_host = os.environ.get("POSTGRES_PRIMARY_HOST", "postgres-primary")
    replica_host = os.environ.get("POSTGRES_REPLICA_HOST", "postgres-replica")

    return {
        "SECRET_KEY": os.environ.get("DJANGO_SECRET_KEY", "dev-streamflix-secret-key"),
        "DEBUG": os.environ.get("DJANGO_DEBUG", "False").lower() == "true",
        "ALLOWED_HOSTS": os.environ.get("DJANGO_ALLOWED_HOSTS", "*").split(","),
        "INSTALLED_APPS": [
            "django.contrib.staticfiles",
            "corsheaders",
            "rest_framework",
            "drf_spectacular",
            "common",
            "api",
        ],
        "MIDDLEWARE": [
            "corsheaders.middleware.CorsMiddleware",
            "common.resilience.NodeHeaderMiddleware",
            "django.middleware.common.CommonMiddleware",
        ],
        "CORS_ALLOW_ALL_ORIGINS": True,
        "CORS_EXPOSE_HEADERS": [
            "X-Served-By",
            "X-Service-Name",
            "X-DB-Source",
            "X-Degraded-Mode",
            "X-Circuit-Breaker",
        ],
        "TEMPLATES": [
            {
                "BACKEND": "django.template.backends.django.DjangoTemplates",
                "DIRS": [],
                "APP_DIRS": True,
                "OPTIONS": {
                    "context_processors": [
                        "django.template.context_processors.request",
                    ],
                },
            },
        ],
        "DATABASES": {
            "default": {
                "ENGINE": "django.db.backends.postgresql",
                "NAME": db_name,
                "USER": db_user,
                "PASSWORD": db_password,
                "HOST": primary_host,
                "PORT": "5432",
                "CONN_MAX_AGE": 0,
                "OPTIONS": {
                    "connect_timeout": 1,
                },
            },
            "replica": {
                "ENGINE": "django.db.backends.postgresql",
                "NAME": db_name,
                "USER": db_user,
                "PASSWORD": db_password,
                "HOST": replica_host,
                "PORT": "5432",
                "CONN_MAX_AGE": 0,
                "OPTIONS": {
                    "connect_timeout": 1,
                },
            },
        },
        "DATABASE_ROUTERS": ["common.db_router.PrimaryReplicaRouter"],
        "LANGUAGE_CODE": "es-es",
        "TIME_ZONE": "America/La_Paz",
        "USE_I18N": True,
        "USE_TZ": False,
        "STATIC_URL": f"{url_prefix}/static/",
        "DEFAULT_AUTO_FIELD": "django.db.models.BigAutoField",
        "REST_FRAMEWORK": {
            "DEFAULT_AUTHENTICATION_CLASSES": [],
            "DEFAULT_PERMISSION_CLASSES": [],
            "UNAUTHENTICATED_USER": None,
            "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
            "DEFAULT_RENDERER_CLASSES": [
                "rest_framework.renderers.JSONRenderer",
            ],
        },
        "SPECTACULAR_SETTINGS": {
            "TITLE": service_title,
            "DESCRIPTION": service_description,
            "VERSION": "1.0.0",
            "SERVE_INCLUDE_SCHEMA": False,
            "SERVERS": [{"url": "/", "description": "Nginx API Gateway"}],
        },
    }
