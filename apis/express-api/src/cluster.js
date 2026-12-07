'use strict';
// Two worker processes (one per hardware thread of physical core 0).
const cluster = require('node:cluster');
const config = require('./config');

if (cluster.isPrimary) {
  for (let i = 0; i < config.workers; i++) cluster.fork();
  cluster.on('exit', (w, code) => {
    console.error(`worker ${w.process.pid} exited (${code})`);
    process.exit(1);           // a crashed worker invalidates the run
  });
} else {
  const app = require('./app');
  app.listen(config.port, () => console.log(`worker ${process.pid} listening on ${config.port}`));
}
