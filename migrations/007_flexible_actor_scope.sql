-- Attribution and conversation isolation for the shared IAchat labor instance.
-- Additive and nullable: preserves existing G.O. records and legacy operator flow.
-- Official events remain immutable; their proposal is the audit parent.
BEGIN;
ALTER TABLE go_record_proposals
    ADD COLUMN IF NOT EXISTS creado_por TEXT,
    ADD COLUMN IF NOT EXISTS origen_conversacion TEXT,
    ADD COLUMN IF NOT EXISTS decidido_por TEXT;
ALTER TABLE go_record_proposals
    ADD CONSTRAINT go_record_proposals_actor_length
    CHECK (creado_por IS NULL OR (char_length(creado_por) BETWEEN 3 AND 64));
ALTER TABLE go_record_proposals
    ADD CONSTRAINT go_record_proposals_conversation_length
    CHECK (origen_conversacion IS NULL OR (char_length(origen_conversacion) BETWEEN 1 AND 100));
ALTER TABLE go_record_proposals
    ADD CONSTRAINT go_record_proposals_actor_pair
    CHECK ((creado_por IS NULL) = (origen_conversacion IS NULL));
COMMIT;
