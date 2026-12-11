from django.db import DatabaseError
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from common.models import Favorito, Visualizacion
from common.resilience import (
    build_health_payload,
    build_resilient_response,
    cache_delete_prefix,
    resilient_read,
)

from .serializers import FavoritoSerializer, VisualizacionSerializer


class HealthView(APIView):
    @extend_schema(summary="Estado de salud del nodo de Interacciones")
    def get(self, request):
        return Response(build_health_payload(), status=status.HTTP_200_OK)


class FavoritoListCreateView(APIView):
    @extend_schema(
        summary="Listar favoritos",
        parameters=[OpenApiParameter("perfil_id", int, description="Filtrar por perfil")],
        responses={200: FavoritoSerializer(many=True)},
    )
    def get(self, request):
        perfil_id = request.query_params.get("perfil_id", "").strip()
        cache_key = f"interacciones:favoritos:list:{perfil_id}"

        def query(db: str):
            qs = Favorito.objects.using(db).select_related("pelicula", "serie").all()
            if perfil_id.isdigit():
                qs = qs.filter(perfil_id=int(perfil_id))
            return FavoritoSerializer(qs, many=True).data

        try:
            data, source, degraded = resilient_read(cache_key, query)
            return build_resilient_response(data, source, degraded)
        except RuntimeError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    @extend_schema(summary="Agregar favorito", request=FavoritoSerializer, responses={201: FavoritoSerializer})
    def post(self, request):
        serializer = FavoritoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            favorito = Favorito.objects.using("default").create(**serializer.validated_data)
            cache_delete_prefix("interacciones:favoritos:")
            cache_delete_prefix("interacciones:resumen:")
            return build_resilient_response(
                FavoritoSerializer(favorito).data, "postgres-primary", False, status.HTTP_201_CREATED
            )
        except DatabaseError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


class FavoritoDeleteView(APIView):
    @extend_schema(summary="Eliminar favorito")
    def delete(self, request, pk: int):
        try:
            deleted, _ = Favorito.objects.using("default").filter(pk=pk).delete()
            if not deleted:
                return Response({"detail": "Favorito no encontrado."}, status=status.HTTP_404_NOT_FOUND)
            cache_delete_prefix("interacciones:favoritos:")
            cache_delete_prefix("interacciones:resumen:")
            return Response(status=status.HTTP_204_NO_CONTENT)
        except DatabaseError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


class VisualizacionListCreateView(APIView):
    @extend_schema(
        summary="Listar visualizaciones",
        parameters=[OpenApiParameter("perfil_id", int, description="Filtrar por perfil")],
        responses={200: VisualizacionSerializer(many=True)},
    )
    def get(self, request):
        perfil_id = request.query_params.get("perfil_id", "").strip()
        cache_key = f"interacciones:visualizaciones:list:{perfil_id}"

        def query(db: str):
            qs = Visualizacion.objects.using(db).select_related("pelicula", "episodio").all()
            if perfil_id.isdigit():
                qs = qs.filter(perfil_id=int(perfil_id))
            return VisualizacionSerializer(qs, many=True).data

        try:
            data, source, degraded = resilient_read(cache_key, query)
            return build_resilient_response(data, source, degraded)
        except RuntimeError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    @extend_schema(
        summary="Registrar visualización",
        request=VisualizacionSerializer,
        responses={201: VisualizacionSerializer},
    )
    def post(self, request):
        serializer = VisualizacionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            vis = Visualizacion.objects.using("default").create(**serializer.validated_data)
            cache_delete_prefix("interacciones:visualizaciones:")
            cache_delete_prefix("interacciones:resumen:")
            return build_resilient_response(
                VisualizacionSerializer(vis).data, "postgres-primary", False, status.HTTP_201_CREATED
            )
        except DatabaseError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


class PerfilResumenView(APIView):
    """
    Devuelve favoritos y visualizaciones de un perfil.
    Consumido por catalogo-service (/api/catalogo/home/<perfil_id>/) a través de Circuit Breaker.
    """

    @extend_schema(summary="Resumen de favoritos y visualizaciones de un perfil")
    def get(self, request, perfil_id: int):
        cache_key = f"interacciones:resumen:{perfil_id}"

        def query(db: str):
            favs = Favorito.objects.using(db).select_related("pelicula", "serie").filter(perfil_id=perfil_id)
            vis = Visualizacion.objects.using(db).select_related("pelicula", "episodio").filter(perfil_id=perfil_id)
            return {
                "perfil_id": perfil_id,
                "favoritos": FavoritoSerializer(favs, many=True).data,
                "visualizaciones": VisualizacionSerializer(vis, many=True).data,
            }

        try:
            data, source, degraded = resilient_read(cache_key, query)
            return build_resilient_response(data, source, degraded)
        except RuntimeError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
