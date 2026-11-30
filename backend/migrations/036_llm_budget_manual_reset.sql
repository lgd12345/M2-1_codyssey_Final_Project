-- Preserve the daily execution counts; manual resets change only the quota baseline.
CREATE TABLE service_llm_budget_reset (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    day DATE NOT NULL,
    covered_starts BIGINT NOT NULL CHECK (covered_starts > 0),
    reset_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX service_llm_budget_reset_latest ON service_llm_budget_reset (day, id DESC);
