from rest_framework import serializers

from common.models import Favorito, Visualizacion


class FavoritoSerializer(serializers.ModelSerializer):
    pelicula_titulo = serializers.CharField(source="pelicula.titulo", read_only=True, default=None)
    serie_titulo = serializers.CharField(source="serie.titulo", read_only=True, default=None)

    class Meta:
        model = Favorito
        fields = [
            "id",
            "perfil",
            "pelicula",
            "pelicula_titulo",
            "serie",
            "serie_titulo",
            "fecha_agregado",
        ]
        read_only_fields = ["id", "fecha_agregado"]

    def validate(self, attrs):
        if attrs.get("pelicula") is None and attrs.get("serie") is None:
            raise serializers.ValidationError("Debe indicar al menos 'pelicula' o 'serie'.")
        return attrs


class VisualizacionSerializer(serializers.ModelSerializer):
    pelicula_titulo = serializers.CharField(source="pelicula.titulo", read_only=True, default=None)
    episodio_titulo = serializers.CharField(source="episodio.titulo", read_only=True, default=None)

    class Meta:
        model = Visualizacion
        fields = [
            "id",
            "perfil",
            "pelicula",
            "pelicula_titulo",
            "episodio",
            "episodio_titulo",
            "porcentaje_visto",
            "fecha_visualizacion",
        ]
        read_only_fields = ["id", "fecha_visualizacion"]

    def validate_porcentaje_visto(self, value):
        if value is not None and (value < 0 or value > 100):
            raise serializers.ValidationError("porcentaje_visto debe estar entre 0 y 100.")
        return value
