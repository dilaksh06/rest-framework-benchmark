// k6 load script - one endpoint at one constant arrival rate (open model).
//
// Environment:
//   BASE_URL  http://<api container IP>:8080
//   ENDPOINT  health | user_by_id | list_users | create_user | login | me
//   RATE      requests per second (integer)
//   DURATION  e.g. 60s
//   TAG       short text, unique per k6 run on the same database
//             (makes the e-mails of create_user unique, e.g. w, s1, m)
//   SUMMARY   path of the JSON summary written at the end
//
// The request sequence is deterministic: request n (0, 1, 2, ... in start
// order) always uses the same user id / page / e-mail for every framework.
import http from 'k6/http';
import exec from 'k6/execution';

const BASE_URL = __ENV.BASE_URL;
const ENDPOINT = __ENV.ENDPOINT;
const RATE = Number(__ENV.RATE);
const DURATION = __ENV.DURATION || '60s';
const TAG = __ENV.TAG || 'r';
const SUMMARY = __ENV.SUMMARY || 'summary.json';

const ENDPOINTS = ['health', 'user_by_id', 'list_users', 'create_user', 'login', 'me'];
if (!BASE_URL) throw new Error('BASE_URL missing');
if (!ENDPOINTS.includes(ENDPOINT)) throw new Error(`invalid ENDPOINT ${ENDPOINT}`);
if (!Number.isInteger(RATE) || RATE <= 0) throw new Error(`invalid RATE ${__ENV.RATE}`);

// Virtual users: ALL are created before the test starts (under 1 s even for
// 1500), so k6 never has to create VUs during the test - creating them mid-test
// dropped requests in the pilot even when VUs were to spare. The cap keeps k6
// in memory. Using all VUs and still dropping requests is flagged (VU-MAX).
const MAX_VUS = Math.min(1500, Math.max(50, RATE));
const PRE_VUS = MAX_VUS;

// Only 200 and 201 are successful; everything else counts in http_req_failed.
http.setResponseCallback(http.expectedStatuses(200, 201));

export const options = {
  discardResponseBodies: true,
  // few tags -> few time series -> less k6 CPU (no per-URL series for /users/<id>)
  systemTags: ['status', 'method', 'error_code', 'expected_response'],
  summaryTrendStats: ['avg', 'min', 'med', 'p(90)', 'p(95)', 'p(99)', 'max'],
  scenarios: {
    main: {
      executor: 'constant-arrival-rate',
      rate: RATE,
      timeUnit: '1s',
      duration: DURATION,
      preAllocatedVUs: PRE_VUS,
      maxVUs: MAX_VUS,
    },
  },
};

const JSON_HEADERS = { headers: { 'Content-Type': 'application/json' } };
let AUTH = null;   // per-VU copy of the /me request parameters

export function setup() {
  const h = http.get(`${BASE_URL}/health`);
  if (h.status !== 200) exec.test.abort(`API not ready (${h.status})`);
  if (ENDPOINT !== 'me') return {};
  const r = http.post(`${BASE_URL}/login`,
    JSON.stringify({ email: 'user1@example.com', password: 'Password123!' }),
    { headers: { 'Content-Type': 'application/json' }, responseType: 'text' });
  if (r.status !== 200) exec.test.abort(`setup login failed (${r.status})`);
  return { token: JSON.parse(r.body).access_token };
}

export default function (data) {
  const n = exec.scenario.iterationInTest;
  switch (ENDPOINT) {
    case 'health':
      http.get(`${BASE_URL}/health`);
      break;
    case 'user_by_id':
      http.get(`${BASE_URL}/users/${(n % 10000) + 1}`);
      break;
    case 'list_users':                                    // pages 1..20
      http.get(`${BASE_URL}/users?page=${(n % 20) + 1}`);
      break;
    case 'create_user':
      http.post(`${BASE_URL}/users`,
        `{"name":"Load ${n}","email":"${TAG}_${n}@example.com","age":${n % 151}}`, JSON_HEADERS);
      break;
    case 'login':
      http.post(`${BASE_URL}/login`,
        `{"email":"user${(n % 10000) + 1}@example.com","password":"Password123!"}`, JSON_HEADERS);
      break;
    case 'me':
      if (AUTH === null) AUTH = { headers: { Authorization: `Bearer ${data.token}` } };
      http.get(`${BASE_URL}/me`, AUTH);
      break;
  }
}

export function handleSummary(data) {
  const m = data.metrics;
  const d = m.http_req_duration.values;
  const line = `${ENDPOINT} rate=${RATE} reqs=${m.http_reqs.values.count}` +
    ` p99=${d['p(99)'].toFixed(2)}ms dropped=${m.dropped_iterations ? m.dropped_iterations.values.count : 0}` +
    ` vus_max=${m.vus_max.values.max}/${MAX_VUS}\n`;
  data.max_vus_configured = MAX_VUS;
  return { [SUMMARY]: JSON.stringify(data), stdout: line };
}
