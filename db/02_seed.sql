-- Step 02 - deterministic seed: 10,000 users, identical in every run.
-- All users share one bcrypt hash (cost 10) of the password  Password123!
-- (verifying a password costs the same whichever user logs in).
INSERT INTO users (name, email, age, password_hash, created_at)
SELECT 'User ' || g,
       'user' || g || '@example.com',
       18 + (g % 63),                                   -- ages 18..80
       '$2b$10$iEkIF0USASEYsY7Wx6Y3ROFC1ZMnYafhBhS.kwRB41x4tQ6ypGT6u',
       timestamptz '2026-01-01 00:00:00+00'
FROM generate_series(1, 10000) AS g;

ANALYZE users;
