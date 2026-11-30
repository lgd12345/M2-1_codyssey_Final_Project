ALTER TABLE service_request
    ADD COLUMN urgency TEXT CHECK (urgency IN ('높음', '보통', '낮음')),
    ADD COLUMN line_down BOOLEAN,
    ADD COLUMN assignee_id UUID REFERENCES app_user(id) ON DELETE SET NULL,
    ADD COLUMN due_at DATE;
