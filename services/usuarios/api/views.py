from django.db import DatabaseError
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from common.models import Perfil, Plan, Usuario
from common.resilience import (
    build_health_payload,
    build_resilient_response,
    cache_delete_prefix,
    resilient_read,
)

from .serializers import PerfilSerializer, PlanSerializer, UsuarioSerializer


class HealthView(APIView):
    @extend_schema(summary="Estado de salud del nodo de Usuarios")
    def get(self, request):
        return Response(build_health_payload(), status=status.HTTP_200_OK)


class PlanListCreateView(APIView):
    @extend_schema(summary="Listar planes de suscripción", responses={200: PlanSerializer(many=True)})
    def get(self, request):
        try:
            data, source, degraded = resilient_read(
                "usuarios:planes:list",
                lambda db: PlanSerializer(Plan.objects.using(db).all(), many=True).data,
            )
            return build_resilient_response(data, source, degraded)
        except RuntimeError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    @extend_schema(summary="Crear plan de suscripción", request=PlanSerializer, responses={201: PlanSerializer})
    def post(self, request):
        serializer = PlanSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            plan = Plan.objects.using("default").create(**serializer.validated_data)
            cache_delete_prefix("usuarios:planes:")
            return build_resilient_response(
                PlanSerializer(plan).data, "postgres-primary", False, status.HTTP_201_CREATED
            )
        except DatabaseError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


class UsuarioListCreateView(APIView):
    @extend_schema(summary="Listar usuarios con su plan y perfiles", responses={200: UsuarioSerializer(many=True)})
    def get(self, request):
        def query(db: str):
            qs = Usuario.objects.using(db).select_related("plan").prefetch_related("perfiles").all()
            return UsuarioSerializer(qs, many=True).data

        try:
            data, source, degraded = resilient_read("usuarios:usuarios:list", query)
            return build_resilient_response(data, source, degraded)
        except RuntimeError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    @extend_schema(summary="Registrar usuario", request=UsuarioSerializer, responses={201: UsuarioSerializer})
    def post(self, request):
        serializer = UsuarioSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            usuario = Usuario.objects.using("default").create(**serializer.validated_data)
            cache_delete_prefix("usuarios:usuarios:")
            return build_resilient_response(
                UsuarioSerializer(usuario).data, "postgres-primary", False, status.HTTP_201_CREATED
            )
        except DatabaseError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


class UsuarioDetailView(APIView):
    @extend_schema(summary="Detalle de usuario", responses={200: UsuarioSerializer})
    def get(self, request, pk: int):
        def query(db: str):
            obj = Usuario.objects.using(db).select_related("plan").prefetch_related("perfiles").filter(pk=pk).first()
            return UsuarioSerializer(obj).data if obj else None

        try:
            data, source, degraded = resilient_read(f"usuarios:usuarios:detail:{pk}", query)
            if data is None:
                return Response({"detail": "Usuario no encontrado."}, status=status.HTTP_404_NOT_FOUND)
            return build_resilient_response(data, source, degraded)
        except RuntimeError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    @extend_schema(summary="Actualizar usuario", request=UsuarioSerializer, responses={200: UsuarioSerializer})
    def put(self, request, pk: int):
        try:
            usuario = Usuario.objects.using("default").filter(pk=pk).first()
            if not usuario:
                return Response({"detail": "Usuario no encontrado."}, status=status.HTTP_404_NOT_FOUND)
            serializer = UsuarioSerializer(usuario, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            for attr, value in serializer.validated_data.items():
                setattr(usuario, attr, value)
            usuario.save(using="default")
            cache_delete_prefix("usuarios:usuarios:")
            return build_resilient_response(UsuarioSerializer(usuario).data, "postgres-primary", False)
        except DatabaseError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    @extend_schema(summary="Eliminar usuario")
    def delete(self, request, pk: int):
        try:
            deleted, _ = Usuario.objects.using("default").filter(pk=pk).delete()
            if not deleted:
                return Response({"detail": "Usuario no encontrado."}, status=status.HTTP_404_NOT_FOUND)
            cache_delete_prefix("usuarios:usuarios:")
            cache_delete_prefix("usuarios:perfiles:")
            return Response(status=status.HTTP_204_NO_CONTENT)
        except DatabaseError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


class PerfilListCreateView(APIView):
    @extend_schema(
        summary="Listar perfiles",
        parameters=[OpenApiParameter("usuario_id", int, description="Filtrar por usuario")],
        responses={200: PerfilSerializer(many=True)},
    )
    def get(self, request):
        usuario_id = request.query_params.get("usuario_id", "").strip()
        cache_key = f"usuarios:perfiles:list:{usuario_id}"

        def query(db: str):
            qs = Perfil.objects.using(db).all()
            if usuario_id.isdigit():
                qs = qs.filter(usuario_id=int(usuario_id))
            return PerfilSerializer(qs, many=True).data

        try:
            data, source, degraded = resilient_read(cache_key, query)
            return build_resilient_response(data, source, degraded)
        except RuntimeError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    @extend_schema(summary="Crear perfil", request=PerfilSerializer, responses={201: PerfilSerializer})
    def post(self, request):
        serializer = PerfilSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            perfil = Perfil.objects.using("default").create(**serializer.validated_data)
            cache_delete_prefix("usuarios:perfiles:")
            cache_delete_prefix("usuarios:usuarios:")
            return build_resilient_response(
                PerfilSerializer(perfil).data, "postgres-primary", False, status.HTTP_201_CREATED
            )
        except DatabaseError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


class PerfilDetailView(APIView):
    @extend_schema(summary="Detalle de perfil", responses={200: PerfilSerializer})
    def get(self, request, pk: int):
        def query(db: str):
            obj = Perfil.objects.using(db).filter(pk=pk).first()
            return PerfilSerializer(obj).data if obj else None

        try:
            data, source, degraded = resilient_read(f"usuarios:perfiles:detail:{pk}", query)
            if data is None:
                return Response({"detail": "Perfil no encontrado."}, status=status.HTTP_404_NOT_FOUND)
            return build_resilient_response(data, source, degraded)
        except RuntimeError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    @extend_schema(summary="Eliminar perfil")
    def delete(self, request, pk: int):
        try:
            deleted, _ = Perfil.objects.using("default").filter(pk=pk).delete()
            if not deleted:
                return Response({"detail": "Perfil no encontrado."}, status=status.HTTP_404_NOT_FOUND)
            cache_delete_prefix("usuarios:perfiles:")
            cache_delete_prefix("usuarios:usuarios:")
            return Response(status=status.HTTP_204_NO_CONTENT)
        except DatabaseError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
