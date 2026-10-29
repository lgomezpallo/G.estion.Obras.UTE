-- Conversación laboral separada de los registros oficiales.
-- Las respuestas de IA nunca se convierten en hechos confirmados por almacenarse aquí.
CREATE TABLE IF NOT EXISTS go_chat_turns (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    message TEXT NOT NULL CHECK (char_length(message) BETWEEN 1 AND 4000),
    reply TEXT NOT NULL CHECK (char_length(reply) > 0),
    phase TEXT NOT NULL,
    proposal_id UUID NULL REFERENCES propuestas(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS go_chat_turns_recent_idx
    ON go_chat_turns (created_at DESC, id DESC);
