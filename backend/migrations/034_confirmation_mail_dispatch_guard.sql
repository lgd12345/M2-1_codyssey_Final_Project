-- Keep pre-034 application versions from claiming a confirmation draft via the old manual UPDATE.
-- This guards application-version mistakes, not arbitrary writers privileged to issue SQL.
ALTER TABLE service_mail_draft
    ADD COLUMN confirmation_attempt BIGINT NOT NULL DEFAULT 0,
    ADD CONSTRAINT service_mail_draft_attempt_check CHECK (
        confirmation_attempt >= 0 AND (verification_kind IS NOT NULL OR confirmation_attempt = 0)
    );

CREATE FUNCTION guard_confirmation_mail_dispatch() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.verification_kind IS NOT NULL AND (NEW.status <> 'draft' OR NEW.confirmation_attempt <> 0) THEN
            RAISE EXCEPTION 'confirmation mail must start as a draft' USING ERRCODE = '23514';
        END IF;
        RETURN NEW;
    END IF;

    IF (NEW.verification_kind, NEW.verification_basis) IS DISTINCT FROM (OLD.verification_kind, OLD.verification_basis) THEN
        RAISE EXCEPTION 'mail verification path cannot be changed' USING ERRCODE = '23514';
    END IF;
    IF OLD.verification_kind IS NULL THEN
        RETURN NEW;
    END IF;

    IF (NEW.request_id, NEW.department_key, NEW.subject, NEW.body)
        IS DISTINCT FROM (OLD.request_id, OLD.department_key, OLD.subject, OLD.body) THEN
        RAISE EXCEPTION 'confirmation draft content cannot be changed' USING ERRCODE = '23514';
    END IF;

    IF NEW.status = 'sending' AND OLD.status IN ('draft', 'failed') THEN
        IF NEW.confirmation_attempt <> OLD.confirmation_attempt + 1 THEN
            RAISE EXCEPTION 'confirmation claim required before dispatch' USING ERRCODE = '23514';
        END IF;
    ELSIF NEW.confirmation_attempt <> OLD.confirmation_attempt OR (
        NEW.status <> OLD.status
        AND NOT (OLD.status = 'sending' AND NEW.status IN ('sent', 'failed'))
        AND NOT (OLD.status IN ('draft', 'failed') AND NEW.status = 'cancelled')
    ) THEN
        RAISE EXCEPTION 'invalid confirmation dispatch transition' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER service_mail_draft_confirmation_guard
    BEFORE INSERT OR UPDATE ON service_mail_draft
    FOR EACH ROW EXECUTE FUNCTION guard_confirmation_mail_dispatch();
