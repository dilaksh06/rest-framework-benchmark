'use strict';
const { Pool } = require('pg');
const config = require('./config');
// One pool per worker process: PG_POOL_MAX (10) connections each.
module.exports = new Pool({ connectionString: config.databaseUrl, max: config.poolMax });
