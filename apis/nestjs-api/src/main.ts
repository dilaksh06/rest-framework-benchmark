import cluster from 'node:cluster';
import { config } from './config';

// Two worker processes (one per hardware thread of physical core 0).
// The primary only starts and watches the workers; the NestJS application is
// loaded in the workers only (as in the Express implementation), so the
// primary does not hold a copy of the framework in memory.
if (cluster.isPrimary) {
  for (let i = 0; i < config.workers; i++) cluster.fork();
  cluster.on('exit', (w, code) => {
    console.error(`worker ${w.process.pid} exited (${code})`);
    process.exit(1);                          // a crashed worker invalidates the run
  });
} else {
  require('./worker');
}
