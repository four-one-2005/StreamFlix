from rest_framework import serializers

from common.models import Perfil, Plan, Usuario


class PlanSerializer(serializers.ModelSerializer):
    class Meta:
        model = Plan
        fields = [
            "id",
            "nombre",
            "precio",
            "calidad",
            "dispositivos_max",
            "activo",
            "fecha_creacion",
        ]
        read_only_fields = ["id", "fecha_creacion"]


class PerfilSerializer(serializers.ModelSerializer):
    class Meta:
        model = Perfil
        fields = [
            "id",
            "usuario",
            "nombre",
            "tipo",
            "idioma",
            "fecha_creacion",
        ]
        read_only_fields = ["id", "fecha_creacion"]


class UsuarioSerializer(serializers.ModelSerializer):
    plan_detalle = PlanSerializer(source="plan", read_only=True)
    perfiles = PerfilSerializer(many=True, read_only=True)

    class Meta:
        model = Usuario
        fields = [
            "id",
            "plan",
            "plan_detalle",
            "nombre",
            "email",
            "pais",
            "fecha_registro",
            "perfiles",
        ]
        read_only_fields = ["id", "fecha_registro"]
