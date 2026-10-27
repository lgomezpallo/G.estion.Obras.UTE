-- Esquema inicial G.O. v1: idempotente, sin datos de producción.
BEGIN;
CREATE TABLE IF NOT EXISTS obras (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  presupuesto TEXT NOT NULL UNIQUE,
  direccion TEXT NOT NULL,
  estado TEXT NOT NULL DEFAULT 'sin_confirmar'
);
CREATE TABLE IF NOT EXISTS propuestas (
  id UUID PRIMARY KEY,
  presupuesto TEXT NOT NULL,
  tipo TEXT NOT NULL,
  estado TEXT NOT NULL,
  fecha DATE NOT NULL,
  descripcion TEXT NOT NULL,
  situacion TEXT NOT NULL DEFAULT 'pendiente' CHECK (situacion IN ('pendiente','confirmada','descartada')),
  creado TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS movimientos (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  obra_id UUID NOT NULL REFERENCES obras(id),
  propuesta_id UUID UNIQUE REFERENCES propuestas(id),
  fecha DATE NOT NULL,
  tipo TEXT NOT NULL,
  estado TEXT NOT NULL,
  descripcion TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS movimientos_obra_fecha ON movimientos(obra_id,fecha DESC);
COMMIT;
