"""
Modelos Django mapeados exactamente a las tablas de bd_clonNetflix.txt.
Todos tienen managed = False para no crear ni alterar tablas en PostgreSQL.
"""

from django.db import models


class Plan(models.Model):
    id = models.BigAutoField(primary_key=True)
    nombre = models.CharField(max_length=30, unique=True)
    precio = models.DecimalField(max_digits=8, decimal_places=2)
    calidad = models.CharField(max_length=20)
    dispositivos_max = models.IntegerField()
    activo = models.BooleanField(default=True)
    fecha_creacion = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = False
        db_table = "planes"
        ordering = ["id"]

    def __str__(self) -> str:
        return self.nombre


class Usuario(models.Model):
    id = models.BigAutoField(primary_key=True)
    plan = models.ForeignKey(Plan, on_delete=models.DO_NOTHING, db_column="plan_id", related_name="usuarios")
    nombre = models.CharField(max_length=100)
    email = models.EmailField(max_length=150, unique=True)
    pais = models.CharField(max_length=50)
    fecha_registro = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = False
        db_table = "usuarios"
        ordering = ["id"]

    def __str__(self) -> str:
        return f"{self.nombre} ({self.email})"


class Perfil(models.Model):
    id = models.BigAutoField(primary_key=True)
    usuario = models.ForeignKey(Usuario, on_delete=models.CASCADE, db_column="usuario_id", related_name="perfiles")
    nombre = models.CharField(max_length=100)
    tipo = models.CharField(max_length=20)
    idioma = models.CharField(max_length=20, default="ES")
    fecha_creacion = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = False
        db_table = "perfiles"
        ordering = ["id"]

    def __str__(self) -> str:
        return f"{self.nombre} ({self.tipo})"


class Genero(models.Model):
    id = models.BigAutoField(primary_key=True)
    nombre = models.CharField(max_length=50, unique=True)

    class Meta:
        managed = False
        db_table = "generos"
        ordering = ["id"]

    def __str__(self) -> str:
        return self.nombre


class Pelicula(models.Model):
    id = models.BigAutoField(primary_key=True)
    titulo = models.CharField(max_length=200)
    descripcion = models.TextField(null=True, blank=True)
    anio = models.IntegerField(null=True, blank=True)
    duracion_minutos = models.IntegerField(null=True, blank=True)
    clasificacion = models.CharField(max_length=20, null=True, blank=True)
    calificacion = models.DecimalField(max_digits=3, decimal_places=1, null=True, blank=True)
    portada_url = models.CharField(max_length=500, null=True, blank=True)
    fecha_creacion = models.DateTimeField(auto_now_add=True)
    generos = models.ManyToManyField(Genero, db_table="pelicula_genero", related_name="peliculas", blank=True)

    class Meta:
        managed = False
        db_table = "peliculas"
        ordering = ["id"]

    def __str__(self) -> str:
        return self.titulo


class Serie(models.Model):
    ESTADO_CHOICES = [
        ("EN_EMISION", "En emisión"),
        ("FINALIZADA", "Finalizada"),
    ]

    id = models.BigAutoField(primary_key=True)
    titulo = models.CharField(max_length=200)
    descripcion = models.TextField(null=True, blank=True)
    anio_lanzamiento = models.IntegerField(null=True, blank=True)
    clasificacion = models.CharField(max_length=20, null=True, blank=True)
    calificacion = models.DecimalField(max_digits=3, decimal_places=1, null=True, blank=True)
    estado = models.CharField(max_length=20, choices=ESTADO_CHOICES, null=True, blank=True)
    portada_url = models.CharField(max_length=500, null=True, blank=True)
    fecha_creacion = models.DateTimeField(auto_now_add=True)
    generos = models.ManyToManyField(Genero, db_table="serie_genero", related_name="series", blank=True)

    class Meta:
        managed = False
        db_table = "series"
        ordering = ["id"]

    def __str__(self) -> str:
        return self.titulo


class Temporada(models.Model):
    id = models.BigAutoField(primary_key=True)
    serie = models.ForeignKey(Serie, on_delete=models.CASCADE, db_column="serie_id", related_name="temporadas")
    numero_temporada = models.IntegerField()
    titulo = models.CharField(max_length=200, null=True, blank=True)
    fecha_estreno = models.DateField(null=True, blank=True)

    class Meta:
        managed = False
        db_table = "temporadas"
        ordering = ["serie_id", "numero_temporada"]
        unique_together = (("serie", "numero_temporada"),)

    def __str__(self) -> str:
        return f"{self.serie_id} - T{self.numero_temporada}"


class Episodio(models.Model):
    id = models.BigAutoField(primary_key=True)
    temporada = models.ForeignKey(Temporada, on_delete=models.CASCADE, db_column="temporada_id", related_name="episodios")
    numero_episodio = models.IntegerField()
    titulo = models.CharField(max_length=200)
    descripcion = models.TextField(null=True, blank=True)
    duracion_minutos = models.IntegerField(null=True, blank=True)
    fecha_lanzamiento = models.DateField(null=True, blank=True)
    video_url = models.CharField(max_length=500, null=True, blank=True)

    class Meta:
        managed = False
        db_table = "episodios"
        ordering = ["temporada_id", "numero_episodio"]
        unique_together = (("temporada", "numero_episodio"),)

    def __str__(self) -> str:
        return f"E{self.numero_episodio}: {self.titulo}"


class Favorito(models.Model):
    id = models.BigAutoField(primary_key=True)
    perfil = models.ForeignKey(Perfil, on_delete=models.CASCADE, db_column="perfil_id", related_name="favoritos")
    pelicula = models.ForeignKey(Pelicula, on_delete=models.DO_NOTHING, db_column="pelicula_id", null=True, blank=True)
    serie = models.ForeignKey(Serie, on_delete=models.DO_NOTHING, db_column="serie_id", null=True, blank=True)
    fecha_agregado = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = False
        db_table = "favoritos"
        ordering = ["-fecha_agregado", "id"]


class Visualizacion(models.Model):
    id = models.BigAutoField(primary_key=True)
    perfil = models.ForeignKey(Perfil, on_delete=models.DO_NOTHING, db_column="perfil_id", related_name="visualizaciones")
    pelicula = models.ForeignKey(Pelicula, on_delete=models.DO_NOTHING, db_column="pelicula_id", null=True, blank=True)
    episodio = models.ForeignKey(Episodio, on_delete=models.DO_NOTHING, db_column="episodio_id", null=True, blank=True)
    porcentaje_visto = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    fecha_visualizacion = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = False
        db_table = "visualizaciones"
        ordering = ["-fecha_visualizacion", "id"]
