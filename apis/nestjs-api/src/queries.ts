// SQL contract (API_CONTRACT.md) - identical in all three implementations.
const USER_COLS = `id, name, email, age,
       to_char(created_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') AS created_at`;
export const Q1_GET_USER = `SELECT ${USER_COLS} FROM users WHERE id = $1`;
export const Q2_LIST_USERS = `SELECT ${USER_COLS} FROM users ORDER BY id LIMIT $1 OFFSET $2`;
export const Q3_INSERT_USER = `INSERT INTO users (name, email, age, password_hash, created_at)
       VALUES ($1, $2, $3, $4, now()) RETURNING ${USER_COLS}`;
export const Q4_LOGIN = `SELECT id, password_hash FROM users WHERE email = $1`;
