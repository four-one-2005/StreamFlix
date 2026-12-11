import logging
import os

import requests
from django.db import DatabaseError
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from common.models import Episodio, Genero, Pelicula, Serie, Temporada
from common.resilience import (
    NODE_ID,
    CircuitBreaker,
    build_health_payload,
    build_resilient_response,
    cache_delete_prefix,
    resilient_read,
)

from .serializers import (
    EpisodioSerializer,
    GeneroSerializer,
    PeliculaSerializer,
    SerieDetalleSerializer,
    SerieSerializer,
    TemporadaSerializer,
)

logger = logging.getLogger("streamflix.catalogo")

INTERACCIONES_BASE_URL = os.environ.get("INTERACCIONES_BASE_URL", "http://nginx/api/interacciones")

interacciones_cb = CircuitBreaker(
    name="interacciones-service",
    failure_threshold=int(os.environ.get("CIRCUIT_BREAKER_FAILURE_THRESHOLD", "3")),
    recovery_timeout=int(os.environ.get("CIRCUIT_BREAKER_RECOVERY_TIMEOUT", "15")),
)


class HealthView(APIView):
    @extend_schema(summary="Estado de salud del nodo de Catálogo y Circuit Breaker")
    def get(self, request):
        payload = build_health_payload(circuit_breaker=interacciones_cb)
        return Response(payload, status=status.HTTP_200_OK)


class GeneroListCreateView(APIView):
    @extend_schema(summary="Listar géneros", responses={200: GeneroSerializer(many=True)})
    def get(self, request):
        try:
            data, source, degraded = resilient_read(
                "catalogo:generos:list",
                lambda db: GeneroSerializer(Genero.objects.using(db).all(), many=True).data,
            )
            return build_resilient_response(data, source, degraded)
        except RuntimeError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    @extend_schema(summary="Crear género", request=GeneroSerializer, responses={201: GeneroSerializer})
    def post(self, request):
        serializer = GeneroSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            genero = Genero.objects.using("default").create(**serializer.validated_data)
            cache_delete_prefix("catalogo:generos:")
            return build_resilient_response(
                GeneroSerializer(genero).data, "postgres-primary", False, status.HTTP_201_CREATED
            )
        except DatabaseError as exc:
            return Response(
                {"detail": "No se pudo escribir en PostgreSQL Primary.", "error": str(exc)},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )


class PeliculaListCreateView(APIView):
    @extend_schema(
        summary="Listar películas",
        parameters=[
            OpenApiParameter("titulo", str, description="Filtrar por título (parcial)"),
            OpenApiParameter("genero_id", int, description="Filtrar por ID de género"),
        ],
        responses={200: PeliculaSerializer(many=True)},
    )
    def get(self, request):
        titulo = request.query_params.get("titulo", "").strip()
        genero_id = request.query_params.get("genero_id", "").strip()
        cache_key = f"catalogo:peliculas:list:{titulo}:{genero_id}"

        def query(db: str):
            qs = Pelicula.objects.using(db).prefetch_related("generos").all()
            if titulo:
                qs = qs.filter(titulo__icontains=titulo)
            if genero_id.isdigit():
                qs = qs.filter(generos__id=int(genero_id))
            return PeliculaSerializer(qs.distinct(), many=True).data

        try:
            data, source, degraded = resilient_read(cache_key, query)
            return build_resilient_response(data, source, degraded)
        except RuntimeError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    @extend_schema(summary="Crear película", request=PeliculaSerializer, responses={201: PeliculaSerializer})
    def post(self, request):
        serializer = PeliculaSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            pelicula = serializer.save()
            cache_delete_prefix("catalogo:peliculas:")
            cache_delete_prefix("catalogo:home:")
            return build_resilient_response(
                PeliculaSerializer(pelicula).data, "postgres-primary", False, status.HTTP_201_CREATED
            )
        except DatabaseError as exc:
            return Response(
                {"detail": "No se pudo crear la película en PostgreSQL Primary.", "error": str(exc)},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )


class PeliculaDetailView(APIView):
    @extend_schema(summary="Detalle de película", responses={200: PeliculaSerializer})
    def get(self, request, pk: int):
        cache_key = f"catalogo:peliculas:detail:{pk}"

        def query(db: str):
            obj = Pelicula.objects.using(db).prefetch_related("generos").filter(pk=pk).first()
            if obj is None:
                return None
            return PeliculaSerializer(obj).data

        try:
            data, source, degraded = resilient_read(cache_key, query)
            if data is None:
                return Response({"detail": "Película no encontrada."}, status=status.HTTP_404_NOT_FOUND)
            return build_resilient_response(data, source, degraded)
        except RuntimeError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    @extend_schema(summary="Actualizar película", request=PeliculaSerializer, responses={200: PeliculaSerializer})
    def put(self, request, pk: int):
        try:
            pelicula = Pelicula.objects.using("default").filter(pk=pk).first()
            if not pelicula:
                return Response({"detail": "Película no encontrada."}, status=status.HTTP_404_NOT_FOUND)
            serializer = PeliculaSerializer(pelicula, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            updated = serializer.save()
            cache_delete_prefix("catalogo:peliculas:")
            cache_delete_prefix("catalogo:home:")
            return build_resilient_response(PeliculaSerializer(updated).data, "postgres-primary", False)
        except DatabaseError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    @extend_schema(summary="Eliminar película")
    def delete(self, request, pk: int):
        try:
            deleted, _ = Pelicula.objects.using("default").filter(pk=pk).delete()
            if not deleted:
                return Response({"detail": "Película no encontrada."}, status=status.HTTP_404_NOT_FOUND)
            cache_delete_prefix("catalogo:peliculas:")
            cache_delete_prefix("catalogo:home:")
            return Response(status=status.HTTP_204_NO_CONTENT)
        except DatabaseError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


class SerieListCreateView(APIView):
    @extend_schema(
        summary="Listar series",
        parameters=[
            OpenApiParameter("titulo", str, description="Filtrar por título"),
            OpenApiParameter("estado", str, description="EN_EMISION o FINALIZADA"),
        ],
        responses={200: SerieSerializer(many=True)},
    )
    def get(self, request):
        titulo = request.query_params.get("titulo", "").strip()
        estado = request.query_params.get("estado", "").strip()
        cache_key = f"catalogo:series:list:{titulo}:{estado}"

        def query(db: str):
            qs = Serie.objects.using(db).prefetch_related("generos").all()
            if titulo:
                qs = qs.filter(titulo__icontains=titulo)
            if estado:
                qs = qs.filter(estado=estado)
            return SerieSerializer(qs, many=True).data

        try:
            data, source, degraded = resilient_read(cache_key, query)
            return build_resilient_response(data, source, degraded)
        except RuntimeError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    @extend_schema(summary="Crear serie", request=SerieSerializer, responses={201: SerieSerializer})
    def post(self, request):
        serializer = SerieSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            serie = serializer.save()
            cache_delete_prefix("catalogo:series:")
            cache_delete_prefix("catalogo:home:")
            return build_resilient_response(
                SerieSerializer(serie).data, "postgres-primary", False, status.HTTP_201_CREATED
            )
        except DatabaseError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


class SerieDetailView(APIView):
    @extend_schema(summary="Detalle de serie con temporadas y episodios", responses={200: SerieDetalleSerializer})
    def get(self, request, pk: int):
        cache_key = f"catalogo:series:detail:{pk}"

        def query(db: str):
            obj = (
                Serie.objects.using(db)
                .prefetch_related("generos", "temporadas__episodios")
                .filter(pk=pk)
                .first()
            )
            if obj is None:
                return None
            return SerieDetalleSerializer(obj).data

        try:
            data, source, degraded = resilient_read(cache_key, query)
            if data is None:
                return Response({"detail": "Serie no encontrada."}, status=status.HTTP_404_NOT_FOUND)
            return build_resilient_response(data, source, degraded)
        except RuntimeError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    @extend_schema(summary="Actualizar serie", request=SerieSerializer, responses={200: SerieSerializer})
    def put(self, request, pk: int):
        try:
            serie = Serie.objects.using("default").filter(pk=pk).first()
            if not serie:
                return Response({"detail": "Serie no encontrada."}, status=status.HTTP_404_NOT_FOUND)
            serializer = SerieSerializer(serie, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            updated = serializer.save()
            cache_delete_prefix("catalogo:series:")
            cache_delete_prefix("catalogo:home:")
            return build_resilient_response(SerieSerializer(updated).data, "postgres-primary", False)
        except DatabaseError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    @extend_schema(summary="Eliminar serie")
    def delete(self, request, pk: int):
        try:
            deleted, _ = Serie.objects.using("default").filter(pk=pk).delete()
            if not deleted:
                return Response({"detail": "Serie no encontrada."}, status=status.HTTP_404_NOT_FOUND)
            cache_delete_prefix("catalogo:series:")
            cache_delete_prefix("catalogo:home:")
            return Response(status=status.HTTP_204_NO_CONTENT)
        except DatabaseError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


class SerieTemporadasView(APIView):
    @extend_schema(summary="Listar temporadas de una serie", responses={200: TemporadaSerializer(many=True)})
    def get(self, request, serie_id: int):
        cache_key = f"catalogo:temporadas:serie:{serie_id}"

        def query(db: str):
            qs = Temporada.objects.using(db).filter(serie_id=serie_id).prefetch_related("episodios")
            return TemporadaSerializer(qs, many=True).data

        try:
            data, source, degraded = resilient_read(cache_key, query)
            return build_resilient_response(data, source, degraded)
        except RuntimeError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    @extend_schema(summary="Crear temporada para una serie", request=TemporadaSerializer, responses={201: TemporadaSerializer})
    def post(self, request, serie_id: int):
        payload = {**request.data, "serie": serie_id}
        serializer = TemporadaSerializer(data=payload)
        serializer.is_valid(raise_exception=True)
        try:
            temporada = Temporada.objects.using("default").create(**serializer.validated_data)
            cache_delete_prefix("catalogo:temporadas:")
            cache_delete_prefix(f"catalogo:series:detail:{serie_id}")
            return build_resilient_response(
                TemporadaSerializer(temporada).data, "postgres-primary", False, status.HTTP_201_CREATED
            )
        except DatabaseError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


class TemporadaEpisodiosView(APIView):
    @extend_schema(summary="Listar episodios de una temporada", responses={200: EpisodioSerializer(many=True)})
    def get(self, request, temporada_id: int):
        cache_key = f"catalogo:episodios:temporada:{temporada_id}"

        def query(db: str):
            qs = Episodio.objects.using(db).filter(temporada_id=temporada_id)
            return EpisodioSerializer(qs, many=True).data

        try:
            data, source, degraded = resilient_read(cache_key, query)
            return build_resilient_response(data, source, degraded)
        except RuntimeError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    @extend_schema(summary="Crear episodio en una temporada", request=EpisodioSerializer, responses={201: EpisodioSerializer})
    def post(self, request, temporada_id: int):
        payload = {**request.data, "temporada": temporada_id}
        serializer = EpisodioSerializer(data=payload)
        serializer.is_valid(raise_exception=True)
        try:
            episodio = Episodio.objects.using("default").create(**serializer.validated_data)
            cache_delete_prefix("catalogo:episodios:")
            cache_delete_prefix("catalogo:series:detail:")
            return build_resilient_response(
                EpisodioSerializer(episodio).data, "postgres-primary", False, status.HTTP_201_CREATED
            )
        except DatabaseError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


class HomePerfilView(APIView):
    """
    Endpoint agregador estilo Netflix Home.
    Demuestra aislamiento de fallos y degradación elegante:
    - Obtiene películas y series desde Catálogo (con failover Replica -> Primary -> Redis).
    - Consulta al microservicio de Interacciones (favoritos y continuar viendo) a través de un Circuit Breaker.
    - Si Interacciones está caído, responde HTTP 200 con el catálogo completo en modo degradado.
    """

    @extend_schema(summary="Home de Netflix para un perfil (con Circuit Breaker y Fallback)")
    def get(self, request, perfil_id: int):
        def query_catalogo(db: str):
            peliculas = PeliculaSerializer(
                Pelicula.objects.using(db).prefetch_related("generos").all(), many=True
            ).data
            series = SerieSerializer(
                Serie.objects.using(db).prefetch_related("generos").all(), many=True
            ).data
            return {"peliculas": peliculas, "series": series}

        try:
            catalogo_data, db_source, db_degraded = resilient_read("catalogo:home:base", query_catalogo)
        except RuntimeError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

        favoritos = []
        continuar_viendo = []
        interacciones_degraded = False
        degraded_reason = None
        interacciones_node = None

        if interacciones_cb.allow_request():
            try:
                resp = requests.get(
                    f"{INTERACCIONES_BASE_URL}/perfiles/{perfil_id}/resumen/",
                    timeout=1.5,
                )
                if resp.status_code == 200:
                    interacciones_cb.record_success()
                    body = resp.json()
                    favoritos = body.get("favoritos", [])
                    continuar_viendo = body.get("visualizaciones", [])
                    interacciones_node = resp.headers.get("X-Served-By")
                else:
                    raise requests.RequestException(f"HTTP {resp.status_code}")
            except Exception as exc:
                interacciones_cb.record_failure()
                interacciones_degraded = True
                degraded_reason = f"Servicio de Interacciones no disponible ({exc}). Se entrega catálogo sin personalización."
                logger.warning("[%s] Circuit Breaker fallo hacia Interacciones: %s", NODE_ID, exc)
        else:
            interacciones_degraded = True
            degraded_reason = (
                "Circuit Breaker ABIERTO para interacciones-service (fail-fast). "
                "Catálogo servido sin esperar timeout."
            )

        is_degraded = db_degraded or interacciones_degraded
        cb_status = interacciones_cb.status_dict()

        payload = {
            "perfil_id": perfil_id,
            "served_by": NODE_ID,
            "interacciones_served_by": interacciones_node,
            "db_source": db_source,
            "degraded": is_degraded,
            "degraded_reason": degraded_reason or (
                "PostgreSQL no disponible; sirviendo catálogo desde caché Redis." if db_degraded else None
            ),
            "circuit_breaker": cb_status,
            "peliculas": catalogo_data["peliculas"],
            "series": catalogo_data["series"],
            "favoritos": favoritos,
            "continuar_viendo": continuar_viendo,
        }

        return build_resilient_response(
            payload,
            source=db_source,
            degraded=is_degraded,
            extra_headers={"X-Circuit-Breaker": cb_status["state"]},
        )
