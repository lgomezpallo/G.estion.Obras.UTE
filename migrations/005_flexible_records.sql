-- Núcleo extensible: definiciones versionadas, propuestas y eventos inmutables.
-- Ningún texto del modelo se ejecuta como SQL ni se confirma sin decisión del operador.
BEGIN;
CREATE TABLE IF NOT EXISTS go_record_types (
    nombre TEXT NOT NULL CHECK (nombre ~ '^[a-z][a-z0-9_]{2,47}$'),
    version INTEGER NOT NULL CHECK (version > 0),
    esquema JSONB NOT NULL CHECK (jsonb_typeof(esquema) = 'object'),
    creado TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (nombre, version)
);
CREATE TABLE IF NOT EXISTS go_record_proposals (
    id UUID PRIMARY KEY,
    accion TEXT NOT NULL CHECK (accion IN ('define_type','record','correct')),
    tipo TEXT NOT NULL,
    version INTEGER,
    presupuesto TEXT,
    datos JSONB NOT NULL CHECK (jsonb_typeof(datos) = 'object'),
    reemplaza UUID,
    origen TEXT NOT NULL CHECK (char_length(origen) BETWEEN 1 AND 4000),
    situacion TEXT NOT NULL DEFAULT 'pendiente'
        CHECK (situacion IN ('pendiente','confirmada','descartada')),
    creado TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS go_record_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    propuesta_id UUID NOT NULL UNIQUE REFERENCES go_record_proposals(id),
    tipo TEXT NOT NULL,
    version INTEGER NOT NULL,
    obra_id UUID REFERENCES obras(id),
    datos JSONB NOT NULL CHECK (jsonb_typeof(datos) = 'object'),
    reemplaza UUID REFERENCES go_record_events(id),
    creado TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (tipo, version) REFERENCES go_record_types(nombre, version)
);
CREATE UNIQUE INDEX IF NOT EXISTS go_record_events_one_correction
    ON go_record_events(reemplaza) WHERE reemplaza IS NOT NULL;
CREATE INDEX IF NOT EXISTS go_record_events_work ON go_record_events(obra_id, creado DESC);
COMMIT;
