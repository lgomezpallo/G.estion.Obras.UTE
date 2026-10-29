-- Referencia separada para propuestas flexibles, sin romper FK de propuestas clásicas.
-- Permite restaurar decisiones pendientes y resueltas tras iniciar otra sesión.
BEGIN;
ALTER TABLE go_chat_turns
    ADD COLUMN IF NOT EXISTS flexible_proposal_id UUID NULL
        REFERENCES go_record_proposals(id) ON DELETE SET NULL;
CREATE INDEX IF NOT EXISTS go_chat_turns_flexible_proposal_idx
    ON go_chat_turns(flexible_proposal_id)
    WHERE flexible_proposal_id IS NOT NULL;
COMMIT;
