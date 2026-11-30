-- Existing global usage/reset tables are retained as historical records.
CREATE TABLE service_llm_ip_usage (
    day DATE NOT NULL,
    client_ip INET NOT NULL CHECK (masklen(client_ip) = CASE family(client_ip) WHEN 4 THEN 32 ELSE 128 END),
    feature TEXT NOT NULL CHECK (feature IN ('analysis', 'chat', 'mail')),
    total BIGINT NOT NULL DEFAULT 0 CHECK (total >= 0),
    covered BIGINT NOT NULL DEFAULT 0 CHECK (covered BETWEEN 0 AND total),
    reset_count INTEGER NOT NULL DEFAULT 0 CHECK (reset_count >= 0),
    reset_at TIMESTAMPTZ,
    PRIMARY KEY (day, client_ip, feature)
);
