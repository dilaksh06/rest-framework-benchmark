# REST API Contract

All three implementations (Express.js, NestJS, FastAPI) must follow this contract
exactly. `scripts/contract_check.sh` verifies it: the response files of the three
frameworks must be byte-for-byte identical (only the JWT value and the
`created_at` of newly created users are masked).

## General

- Container port 8080, no published host port (clients use the container IP).
- 2 worker processes, 10 database connections per process.
- Responses are compact JSON (no spaces), keys in the order shown below.
- `password_hash` is never returned.
- Every error body: `{"error":"<message>"}` with one of the fixed messages below.
- No ETag header, no `X-Powered-By` header, no per-request access log.
- Unknown route: `404 {"error":"not found"}`.
- Unexpected server error: `500 {"error":"internal error"}`.

## User object (key order fixed)

    {"id":1,"name":"User 1","email":"user1@example.com","age":19,"created_at":"2026-01-01T00:00:00Z"}

## Positive integer parameters (`:id`, `page`)

Valid only if the text is digits without leading zero or sign, value 1..2147483647
(PostgreSQL `integer`). Anything else (`0`, `-1`, `1.5`, `abc`, `2147483648`) is invalid.

## A. GET /health
`200 {"status":"ok"}` - no database access.

## B. GET /users/:id
- invalid id -> `400 {"error":"invalid id"}`
- not found -> `404 {"error":"user not found"}`
- found -> `200` user object (Q1)

## C. GET /users?page=n
- `page` optional, default 1; invalid -> `400 {"error":"invalid page"}`
- page size 50, ordered by id (Q2 with `$1 = 50`, `$2 = (page-1)*50`)
- `200 {"page":<n>,"limit":50,"data":[...]}`; beyond the end `data` is `[]`

## D. POST /users
Body `{"name":..., "email":..., "age":...}`; unknown extra fields are ignored.
- `name`: JSON string; leading/trailing whitespace is removed, then length 1..100;
  the **trimmed** name is stored.
- `email`: JSON string, max 255 characters, valid e-mail syntax; stored as sent.
- `age`: JSON integer (not a string, not 30.5), 0..150.
- any violation, missing field, malformed or empty JSON -> `400 {"error":"invalid request body"}`
- e-mail exists (SQLSTATE 23505) -> `409 {"error":"email already exists"}`
- created -> `201` user object (Q3; `password_hash` = the fixed seed hash)

## E. POST /login
Body `{"email":..., "password":...}`
- `email`: JSON string, max 255, valid e-mail syntax; `password`: non-empty JSON string
- violation -> `400 {"error":"invalid request body"}`
- unknown e-mail or wrong password -> `401 {"error":"invalid credentials"}`
- success -> `200 {"access_token":"<JWT>","token_type":"bearer"}`
- password check: asynchronous / non-blocking bcrypt compare
- JWT: HS256, secret `JWT_SECRET`, payload `{"sub":"<id as string>","iat":..,"exp":..}`, exp = iat + 3600

## F. GET /me
Header `Authorization: Bearer <JWT>`
- missing header, other scheme, bad or expired token -> `401 {"error":"unauthorized"}`
- valid token -> user object (Q1 with the id from `sub`); user deleted -> `404 {"error":"user not found"}`

## SQL contract (identical statements in all implementations)

    -- user columns
    id, name, email, age,
    to_char(created_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') AS created_at

    Q1  SELECT <user columns> FROM users WHERE id = $1
    Q2  SELECT <user columns> FROM users ORDER BY id LIMIT $1 OFFSET $2
    Q3  INSERT INTO users (name, email, age, password_hash, created_at)
        VALUES ($1, $2, $3, $4, now()) RETURNING <user columns>
    Q4  SELECT id, password_hash FROM users WHERE email = $1
