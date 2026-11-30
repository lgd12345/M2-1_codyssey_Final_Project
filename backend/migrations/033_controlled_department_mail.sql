ALTER TABLE service_mail_draft
    ADD COLUMN verification_kind TEXT,
    ADD COLUMN verification_basis TEXT,
    ADD CONSTRAINT service_mail_draft_verification_check CHECK (
        (verification_kind IS NULL AND verification_basis IS NULL)
        OR (verification_kind IS NOT NULL AND verification_kind IN ('alarm', 'part_compatibility')
            AND verification_basis IS NOT NULL AND verification_basis ~ '^[0-9a-f]{64}$')
    );
