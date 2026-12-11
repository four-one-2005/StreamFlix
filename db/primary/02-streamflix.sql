-- =====================================================
-- ESQUEMA STREAMFLIX (exacto a bd_clonNetflix.txt)
-- =====================================================

-- =====================================================
-- PLANES
-- =====================================================

CREATE TABLE planes (
    id BIGSERIAL PRIMARY KEY,
    nombre VARCHAR(30) NOT NULL UNIQUE,
    precio NUMERIC(8,2) NOT NULL CHECK (precio >= 0),
    calidad VARCHAR(20) NOT NULL,
    dispositivos_max INTEGER NOT NULL CHECK (dispositivos_max > 0),
    activo BOOLEAN DEFAULT TRUE,
    fecha_creacion TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- =====================================================
-- USUARIOS
-- =====================================================

CREATE TABLE usuarios (
    id BIGSERIAL PRIMARY KEY,

    plan_id BIGINT NOT NULL,

    nombre VARCHAR(100) NOT NULL,

    email VARCHAR(150) NOT NULL UNIQUE,

    pais VARCHAR(50) NOT NULL,

    fecha_registro TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_usuario_plan
        FOREIGN KEY(plan_id)
        REFERENCES planes(id)
);

-- =====================================================
-- PERFILES
-- =====================================================

CREATE TABLE perfiles (
    id BIGSERIAL PRIMARY KEY,

    usuario_id BIGINT NOT NULL,

    nombre VARCHAR(100) NOT NULL,

    tipo VARCHAR(20) NOT NULL,

    idioma VARCHAR(20) DEFAULT 'ES',

    fecha_creacion TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_perfil_usuario
        FOREIGN KEY(usuario_id)
        REFERENCES usuarios(id)
        ON DELETE CASCADE
);

-- =====================================================
-- GENEROS
-- =====================================================

CREATE TABLE generos (
    id BIGSERIAL PRIMARY KEY,

    nombre VARCHAR(50) NOT NULL UNIQUE
);

-- =====================================================
-- PELICULAS
-- =====================================================

CREATE TABLE peliculas (
    id BIGSERIAL PRIMARY KEY,

    titulo VARCHAR(200) NOT NULL,

    descripcion TEXT,

    anio INTEGER CHECK(anio > 1900),

    duracion_minutos INTEGER CHECK(duracion_minutos > 0),

    clasificacion VARCHAR(20),

    calificacion NUMERIC(3,1)
        CHECK(calificacion >= 0 AND calificacion <= 5),

    portada_url VARCHAR(500),

    fecha_creacion TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- =====================================================
-- PELICULA_GENERO
-- =====================================================

CREATE TABLE pelicula_genero (

    pelicula_id BIGINT NOT NULL,

    genero_id BIGINT NOT NULL,

    PRIMARY KEY(pelicula_id,genero_id),

    FOREIGN KEY(pelicula_id)
        REFERENCES peliculas(id)
        ON DELETE CASCADE,

    FOREIGN KEY(genero_id)
        REFERENCES generos(id)
);

-- =====================================================
-- SERIES
-- =====================================================

CREATE TABLE series (

    id BIGSERIAL PRIMARY KEY,

    titulo VARCHAR(200) NOT NULL,

    descripcion TEXT,

    anio_lanzamiento INTEGER,

    clasificacion VARCHAR(20),

    calificacion NUMERIC(3,1)
        CHECK(calificacion >= 0 AND calificacion <= 5),

    estado VARCHAR(20)
        CHECK(estado IN
        (
            'EN_EMISION',
            'FINALIZADA'
        )),

    portada_url VARCHAR(500),

    fecha_creacion TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- =====================================================
-- SERIE_GENERO
-- =====================================================

CREATE TABLE serie_genero (

    serie_id BIGINT NOT NULL,

    genero_id BIGINT NOT NULL,

    PRIMARY KEY(serie_id,genero_id),

    FOREIGN KEY(serie_id)
        REFERENCES series(id)
        ON DELETE CASCADE,

    FOREIGN KEY(genero_id)
        REFERENCES generos(id)
);

-- =====================================================
-- TEMPORADAS
-- =====================================================

CREATE TABLE temporadas (

    id BIGSERIAL PRIMARY KEY,

    serie_id BIGINT NOT NULL,

    numero_temporada INTEGER NOT NULL,

    titulo VARCHAR(200),

    fecha_estreno DATE,

    UNIQUE(serie_id,numero_temporada),

    FOREIGN KEY(serie_id)
        REFERENCES series(id)
        ON DELETE CASCADE
);

-- =====================================================
-- EPISODIOS
-- =====================================================

CREATE TABLE episodios (

    id BIGSERIAL PRIMARY KEY,

    temporada_id BIGINT NOT NULL,

    numero_episodio INTEGER NOT NULL,

    titulo VARCHAR(200) NOT NULL,

    descripcion TEXT,

    duracion_minutos INTEGER
        CHECK(duracion_minutos > 0),

    fecha_lanzamiento DATE,

    video_url VARCHAR(500),

    UNIQUE(temporada_id,numero_episodio),

    FOREIGN KEY(temporada_id)
        REFERENCES temporadas(id)
        ON DELETE CASCADE
);

-- =====================================================
-- FAVORITOS
-- =====================================================

CREATE TABLE favoritos (

    id BIGSERIAL PRIMARY KEY,

    perfil_id BIGINT NOT NULL,

    pelicula_id BIGINT,

    serie_id BIGINT,

    fecha_agregado TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY(perfil_id)
        REFERENCES perfiles(id)
        ON DELETE CASCADE,

    FOREIGN KEY(pelicula_id)
        REFERENCES peliculas(id),

    FOREIGN KEY(serie_id)
        REFERENCES series(id),

    CHECK (
        pelicula_id IS NOT NULL
        OR
        serie_id IS NOT NULL
    )
);

-- =====================================================
-- VISUALIZACIONES
-- =====================================================

CREATE TABLE visualizaciones (

    id BIGSERIAL PRIMARY KEY,

    perfil_id BIGINT NOT NULL,

    pelicula_id BIGINT,

    episodio_id BIGINT,

    porcentaje_visto NUMERIC(5,2)
        CHECK (
            porcentaje_visto >= 0
            AND
            porcentaje_visto <= 100
        ),

    fecha_visualizacion TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY(perfil_id)
        REFERENCES perfiles(id),

    FOREIGN KEY(pelicula_id)
        REFERENCES peliculas(id),

    FOREIGN KEY(episodio_id)
        REFERENCES episodios(id)
);

-- =====================================================
-- INDICES
-- =====================================================

CREATE INDEX idx_peliculas_titulo
ON peliculas(titulo);

CREATE INDEX idx_series_titulo
ON series(titulo);

CREATE INDEX idx_temporadas_serie
ON temporadas(serie_id);

CREATE INDEX idx_episodios_temporada
ON episodios(temporada_id);

CREATE INDEX idx_visualizaciones_perfil
ON visualizaciones(perfil_id);

CREATE INDEX idx_favoritos_perfil
ON favoritos(perfil_id);

-- =====================================================
-- DATOS INICIALES
-- =====================================================

INSERT INTO planes
(nombre,precio,calidad,dispositivos_max)
VALUES
('Basico',7.99,'HD',1),
('Estandar',12.99,'FULL_HD',2),
('Premium',17.99,'4K',4);

INSERT INTO usuarios
(plan_id,nombre,email,pais)
VALUES
(3,'Juan Perez','juan@streamflix.com','Bolivia'),
(2,'Maria Rojas','maria@streamflix.com','Bolivia');

INSERT INTO perfiles
(usuario_id,nombre,tipo)
VALUES
(1,'Juan','ADULTO'),
(1,'Kids','INFANTIL'),
(2,'Maria','ADULTO');

INSERT INTO generos(nombre)
VALUES
('Accion'),
('Aventura'),
('Drama'),
('Comedia'),
('Ciencia Ficcion'),
('Fantasia'),
('Superheroes'),
('Terror');

INSERT INTO peliculas
(
titulo,
descripcion,
anio,
duracion_minutos,
clasificacion,
calificacion
)
VALUES
(
'Interstellar',
'Viaje espacial para salvar la humanidad',
2014,
169,
'PG13',
5.0
),
(
'Avengers Endgame',
'Batalla final contra Thanos',
2019,
181,
'PG13',
4.9
),
(
'Dune Parte 2',
'Guerra por Arrakis',
2024,
166,
'PG13',
4.8
);

INSERT INTO series
(
titulo,
descripcion,
anio_lanzamiento,
clasificacion,
calificacion,
estado
)
VALUES
(
'Stranger Things',
'Misterio y ciencia ficcion',
2016,
'TV14',
4.9,
'EN_EMISION'
),
(
'Wednesday',
'Merlina Addams',
2022,
'TV14',
4.7,
'EN_EMISION'
),
(
'Dark',
'Viajes en el tiempo',
2017,
'TVMA',
4.9,
'FINALIZADA'
);

INSERT INTO temporadas
(
serie_id,
numero_temporada,
titulo
)
VALUES
(1,1,'Temporada 1'),
(1,2,'Temporada 2'),
(2,1,'Temporada 1'),
(3,1,'Temporada 1');

INSERT INTO episodios
(
temporada_id,
numero_episodio,
titulo,
duracion_minutos
)
VALUES
(1,1,'La desaparicion de Will Byers',48),
(1,2,'La loca de Maple Street',55),
(2,1,'MADMAX',56),
(3,1,'Miércoles nace para ser diferente',58),
(4,1,'Secretos',57);

INSERT INTO favoritos
(
perfil_id,
pelicula_id
)
VALUES
(1,1),
(1,2),
(3,3);

INSERT INTO visualizaciones
(
perfil_id,
pelicula_id,
porcentaje_visto
)
VALUES
(1,1,100),
(1,2,75),
(3,3,45);
