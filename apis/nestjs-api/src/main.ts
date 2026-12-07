import 'reflect-metadata';
import cluster from 'node:cluster';
import { NestFactory } from '@nestjs/core';
import type { NestExpressApplication } from '@nestjs/platform-express';
import { AppModule } from './app.module';
import { ErrorFilter } from './common/error.filter';
import { config } from './config';

async function bootstrap() {
  // default Express adapter; startup log only (no per-request logging)
  const app = await NestFactory.create<NestExpressApplication>(AppModule, { logger: ['error', 'warn'] });
  app.disable('x-powered-by');
  app.set('etag', false);                     // same as the Express implementation
  app.useGlobalFilters(new ErrorFilter());
  await app.listen(config.port);
  console.log(`worker ${process.pid} listening on ${config.port}`);
}

// Two worker processes (one per hardware thread of physical core 0).
if (cluster.isPrimary) {
  for (let i = 0; i < config.workers; i++) cluster.fork();
  cluster.on('exit', (w, code) => {
    console.error(`worker ${w.process.pid} exited (${code})`);
    process.exit(1);                          // a crashed worker invalidates the run
  });
} else {
  void bootstrap();
}
