from rest_framework import serializers

from common.models import Episodio, Genero, Pelicula, Serie, Temporada


class GeneroSerializer(serializers.ModelSerializer):
    class Meta:
        model = Genero
        fields = ["id", "nombre"]


class PeliculaSerializer(serializers.ModelSerializer):
    generos = GeneroSerializer(many=True, read_only=True)
    genero_ids = serializers.ListField(
        child=serializers.IntegerField(),
        write_only=True,
        required=False,
    )

    class Meta:
        model = Pelicula
        fields = [
            "id",
            "titulo",
            "descripcion",
            "anio",
            "duracion_minutos",
            "clasificacion",
            "calificacion",
            "portada_url",
            "fecha_creacion",
            "generos",
            "genero_ids",
        ]
        read_only_fields = ["id", "fecha_creacion"]

    def create(self, validated_data):
        genero_ids = validated_data.pop("genero_ids", [])
        pelicula = Pelicula.objects.using("default").create(**validated_data)
        if genero_ids:
            generos = Genero.objects.using("default").filter(id__in=genero_ids)
            pelicula.generos.set(generos)
        return pelicula

    def update(self, instance, validated_data):
        genero_ids = validated_data.pop("genero_ids", None)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save(using="default")
        if genero_ids is not None:
            generos = Genero.objects.using("default").filter(id__in=genero_ids)
            instance.generos.set(generos)
        return instance


class EpisodioSerializer(serializers.ModelSerializer):
    class Meta:
        model = Episodio
        fields = [
            "id",
            "temporada",
            "numero_episodio",
            "titulo",
            "descripcion",
            "duracion_minutos",
            "fecha_lanzamiento",
            "video_url",
        ]
        read_only_fields = ["id"]


class TemporadaSerializer(serializers.ModelSerializer):
    episodios = EpisodioSerializer(many=True, read_only=True)

    class Meta:
        model = Temporada
        fields = [
            "id",
            "serie",
            "numero_temporada",
            "titulo",
            "fecha_estreno",
            "episodios",
        ]
        read_only_fields = ["id"]


class SerieSerializer(serializers.ModelSerializer):
    generos = GeneroSerializer(many=True, read_only=True)
    genero_ids = serializers.ListField(
        child=serializers.IntegerField(),
        write_only=True,
        required=False,
    )

    class Meta:
        model = Serie
        fields = [
            "id",
            "titulo",
            "descripcion",
            "anio_lanzamiento",
            "clasificacion",
            "calificacion",
            "estado",
            "portada_url",
            "fecha_creacion",
            "generos",
            "genero_ids",
        ]
        read_only_fields = ["id", "fecha_creacion"]

    def create(self, validated_data):
        genero_ids = validated_data.pop("genero_ids", [])
        serie = Serie.objects.using("default").create(**validated_data)
        if genero_ids:
            generos = Genero.objects.using("default").filter(id__in=genero_ids)
            serie.generos.set(generos)
        return serie

    def update(self, instance, validated_data):
        genero_ids = validated_data.pop("genero_ids", None)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save(using="default")
        if genero_ids is not None:
            generos = Genero.objects.using("default").filter(id__in=genero_ids)
            instance.generos.set(generos)
        return instance


class SerieDetalleSerializer(SerieSerializer):
    temporadas = TemporadaSerializer(many=True, read_only=True)

    class Meta(SerieSerializer.Meta):
        fields = SerieSerializer.Meta.fields + ["temporadas"]
