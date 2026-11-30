-- Intake type review: operators can correct (or explicitly confirm) the type a customer chose.
-- original_reason keeps the customer's first choice when a correction changes it; reason_reviewed marks that an
-- operator has looked at the type (the "type needs checking" flag is computed at read time and hidden afterwards);
-- reason_changed_at lets the screen tell whether an existing analysis predates the correction.
ALTER TABLE service_request
    ADD COLUMN IF NOT EXISTS original_reason TEXT,
    ADD COLUMN IF NOT EXISTS reason_reviewed BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS reason_changed_at TIMESTAMPTZ;
ALTER TABLE service_request DROP CONSTRAINT IF EXISTS service_request_original_reason_check;
ALTER TABLE service_request ADD CONSTRAINT service_request_original_reason_check CHECK (original_reason IS NULL OR original_reason IN (
 '공구 교환 이상','스핀들 이상','이송축 이상','유압·공압·윤활 이상','알람·전장 이상','가공 정밀도 이상','부품 교체·문의','교육·기술지원','기타 증상'));
