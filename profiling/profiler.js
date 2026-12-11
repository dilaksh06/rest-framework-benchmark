'use strict';
// Preloaded only in profiling runs (NODE_OPTIONS=--require /prof/profiler.js).
// Uses V8's built-in sampling CPU profiler through the inspector API, so the
// application code is unchanged and nothing is recorded during start-up/warm-up:
//   SIGUSR2  -> start profiling (sampling interval 1 ms)
//   SIGTERM  -> stop, write <PROF_OUT>/<pid>.cpuprofile, exit
const inspector = require('node:inspector');
const fs = require('node:fs');

const OUT_DIR = process.env.PROF_OUT || '/prof/out';
const session = new inspector.Session();
session.connect();
let running = false;

process.on('SIGUSR2', () => {
  if (running) return;
  session.post('Profiler.enable', () =>
    session.post('Profiler.setSamplingInterval', { interval: 1000 }, () =>
      session.post('Profiler.start', () => { running = true; })));
});

process.on('SIGTERM', () => {
  if (!running) process.exit(0);
  session.post('Profiler.stop', (err, res) => {
    if (!err) fs.writeFileSync(`${OUT_DIR}/${process.pid}.cpuprofile`, JSON.stringify(res.profile));
    process.exit(0);
  });
});
