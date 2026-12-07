'use strict';
const express = require('express');
const bcrypt = require('bcrypt');
const jwt = require('jsonwebtoken');
const { body, validationResult } = require('express-validator');
const pool = require('./db');
const Q = require('./queries');
const config = require('./config');

const PAGE_SIZE = 50;
const INT4_MAX = 2147483647;

const app = express();
app.disable('x-powered-by');
app.set('etag', false);        // same in NestJS; FastAPI sends no ETag either
app.use(express.json());

// ---- helpers -------------------------------------------------------
const fail = (res, status, error) => res.status(status).json({ error });

// Positive integer in path/query: digits only, 1..2147483647 (PostgreSQL integer)
function parsePositiveInt(s) {
  if (typeof s !== 'string' || !/^[1-9][0-9]{0,9}$/.test(s)) return null;
  const n = Number(s);
  return n <= INT4_MAX ? n : null;
}

// 400 with one fixed message when any validator failed
function checkBody(req, res, next) {
  if (!validationResult(req).isEmpty()) return fail(res, 400, 'invalid request body');
  next();
}

const isJsonInteger = (v) => typeof v === 'number' && Number.isInteger(v);

// ---- authentication middleware for GET /me -------------------------
function requireAuth(req, res, next) {
  const h = req.get('authorization');
  if (!h || !h.startsWith('Bearer ')) return fail(res, 401, 'unauthorized');
  try {
    const payload = jwt.verify(h.slice(7), config.jwtSecret, { algorithms: ['HS256'] });
    const id = typeof payload.sub === 'string' ? parsePositiveInt(payload.sub) : null;
    if (id === null) return fail(res, 401, 'unauthorized');
    req.userId = id;
    next();
  } catch {
    return fail(res, 401, 'unauthorized');
  }
}

// ---- routes ----------------------------------------------------------
app.get('/health', (req, res) => {
  res.status(200).json({ status: 'ok' });
});

app.get('/users/:id', async (req, res) => {
  const id = parsePositiveInt(req.params.id);
  if (id === null) return fail(res, 400, 'invalid id');
  const { rows } = await pool.query(Q.Q1_GET_USER, [id]);
  if (rows.length === 0) return fail(res, 404, 'user not found');
  res.status(200).json(rows[0]);
});

app.get('/users', async (req, res) => {
  let page = 1;
  if (req.query.page !== undefined) {
    page = parsePositiveInt(req.query.page);
    if (page === null) return fail(res, 400, 'invalid page');
  }
  const { rows } = await pool.query(Q.Q2_LIST_USERS, [PAGE_SIZE, (page - 1) * PAGE_SIZE]);
  res.status(200).json({ page, limit: PAGE_SIZE, data: rows });
});

app.post(
  '/users',
  body('name').isString().bail().trim().isLength({ min: 1, max: 100 }),
  body('email').isString().bail().isLength({ max: 255 }).bail().isEmail(),
  body('age').custom(isJsonInteger).bail().isInt({ min: 0, max: 150 }),
  checkBody,
  async (req, res) => {
    const { name, email, age } = req.body;      // name is already trimmed
    try {
      const { rows } = await pool.query(Q.Q3_INSERT_USER, [name, email, age, config.seedPasswordHash]);
      res.status(201).json(rows[0]);
    } catch (err) {
      if (err.code === '23505') return fail(res, 409, 'email already exists');
      throw err;
    }
  },
);

app.post(
  '/login',
  body('email').isString().bail().isLength({ max: 255 }).bail().isEmail(),
  body('password').isString().bail().isLength({ min: 1 }),
  checkBody,
  async (req, res) => {
    const { email, password } = req.body;
    const { rows } = await pool.query(Q.Q4_LOGIN, [email]);
    if (rows.length === 0 || !(await bcrypt.compare(password, rows[0].password_hash))) {
      return fail(res, 401, 'invalid credentials');
    }
    const token = jwt.sign({ sub: String(rows[0].id) }, config.jwtSecret, {
      algorithm: 'HS256',
      expiresIn: config.jwtExpiresSeconds,
    });
    res.status(200).json({ access_token: token, token_type: 'bearer' });
  },
);

app.get('/me', requireAuth, async (req, res) => {
  const { rows } = await pool.query(Q.Q1_GET_USER, [req.userId]);
  if (rows.length === 0) return fail(res, 404, 'user not found');
  res.status(200).json(rows[0]);
});

// ---- fallbacks -------------------------------------------------------
app.use((req, res) => fail(res, 404, 'not found'));

// eslint-disable-next-line no-unused-vars
app.use((err, req, res, next) => {
  if (err.type === 'entity.parse.failed') return fail(res, 400, 'invalid request body');
  console.error(err);
  fail(res, 500, 'internal error');
});

module.exports = app;
