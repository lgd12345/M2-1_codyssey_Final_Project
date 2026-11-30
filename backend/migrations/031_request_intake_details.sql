ALTER TABLE service_request
    ADD COLUMN serial_number TEXT CHECK (char_length(serial_number) BETWEEN 1 AND 80),
    ADD COLUMN nc_series TEXT CHECK (char_length(nc_series) BETWEEN 1 AND 80),
    ADD COLUMN occurrence_conditions TEXT CHECK (char_length(occurrence_conditions) BETWEEN 1 AND 1000);
