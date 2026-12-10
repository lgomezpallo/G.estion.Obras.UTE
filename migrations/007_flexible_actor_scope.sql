-- Attribution and conversation isolation for the shared IAchat labor instance.
-- Additive and idempotent: preserves existing G.O. records and legacy flow.
-- Official events remain immutable; their proposal is the audit parent.
BEGIN;
ALTER TABLE go_record_proposals
    ADD COLUMN IF NOT EXISTS creado_por TEXT,
    ADD COLUMN IF NOT EXISTS origen_conversacion TEXT,
    ADD COLUMN IF NOT EXISTS decidido_por TEXT;
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'go_record_proposals'::regclass
          AND conname = 'go_record_proposals_actor_length'
    ) THEN
        ALTER TABLE go_record_proposals
            ADD CONSTRAINT go_record_proposals_actor_length
            CHECK (creado_por IS NULL OR (char_length(creado_por) BETWEEN 3 AND 64));
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'go_record_proposals'::regclass
          AND conname = 'go_record_proposals_conversation_length'
    ) THEN
        ALTER TABLE go_record_proposals
            ADD CONSTRAINT go_record_proposals_conversation_length
            CHECK (origen_conversacion IS NULL OR (char_length(origen_conversacion) BETWEEN 1 AND 100));
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'go_record_proposals'::regclass
          AND conname = 'go_record_proposals_actor_pair'
    ) THEN
        ALTER TABLE go_record_proposals
            ADD CONSTRAINT go_record_proposals_actor_pair
            CHECK ((creado_por IS NULL) = (origen_conversacion IS NULL));
    END IF;
END $$;
COMMIT;
