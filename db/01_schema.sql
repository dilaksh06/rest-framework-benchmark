-- Step 02 - schema (runs once, when a fresh database container starts)
CREATE TABLE users (
    id            integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name          varchar(100) NOT NULL,
    email         varchar(255) NOT NULL UNIQUE,   -- unique index = login lookup
    age           integer      NOT NULL CHECK (age BETWEEN 0 AND 150),
    password_hash text         NOT NULL,
    created_at    timestamptz  NOT NULL DEFAULT now()
);
