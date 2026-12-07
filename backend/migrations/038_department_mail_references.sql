ALTER TABLE service_mail_draft
    ADD COLUMN mail_references JSONB NOT NULL DEFAULT '[]'::JSONB,
    ADD CONSTRAINT service_mail_references_array CHECK (jsonb_typeof(mail_references) = 'array');
