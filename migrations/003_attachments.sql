-- Adjuntos limitados de G.O.: sin acceso público y sin dependencias de Router.
BEGIN;
CREATE TABLE IF NOT EXISTS go_adjuntos (
  id UUID PRIMARY KEY,
  nombre TEXT NOT NULL,
  formato TEXT NOT NULL CHECK (formato IN ('pdf','png','jpeg')),
  tamano INTEGER NOT NULL CHECK (tamano BETWEEN 1 AND 5242880),
  sha256 TEXT NOT NULL,
  contenido BYTEA,
  presupuesto TEXT REFERENCES obras(presupuesto) ON DELETE SET NULL,
  estado TEXT NOT NULL DEFAULT 'pendiente'
    CHECK (estado IN ('pendiente','confirmado','descartado')),
  creado TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK (estado <> 'descartado' OR contenido IS NULL)
);
-- Metadatos versionados, sin nuevas tablas ni guardar hechos automáticamente.
ALTER TABLE go_adjuntos ADD COLUMN IF NOT EXISTS analisis JSONB NOT NULL DEFAULT '{}'::jsonb;
CREATE INDEX IF NOT EXISTS go_adjuntos_estado_creado ON go_adjuntos(estado, creado DESC);
COMMIT;
