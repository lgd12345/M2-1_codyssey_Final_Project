CREATE TABLE service_llm_budget (
    singleton BOOLEAN PRIMARY KEY DEFAULT TRUE CHECK (singleton),
    daily_limit INTEGER NOT NULL CHECK (daily_limit BETWEEN 0 AND 10000),
    updated_by UUID REFERENCES app_user(id) ON DELETE SET NULL,
    updated_at TIMESTAMPTZ
);
INSERT INTO service_llm_budget (daily_limit) VALUES (20);

CREATE TABLE service_llm_daily_usage (
    day DATE NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('analysis', 'reanalysis', 'chat', 'mail')),
    starts INTEGER NOT NULL CHECK (starts > 0),
    PRIMARY KEY (day, kind)
);
