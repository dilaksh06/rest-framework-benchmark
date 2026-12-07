import 'reflect-metadata';
import { NestFactory } from '@nestjs/core';
import type { NestExpressApplication } from '@nestjs/platform-express';
import { AppModule } from './app.module';
import { ErrorFilter } from './common/error.filter';
import { config } from './config';

// One worker process: the whole NestJS application (loaded only in workers).
async function bootstrap() {
  // default Express adapter; startup log only (no per-request logging)
  const app = await NestFactory.create<NestExpressApplication>(AppModule, { logger: ['error', 'warn'] });
  app.disable('x-powered-by');
  app.set('etag', false);                     // same as the Express implementation
  app.useGlobalFilters(new ErrorFilter());
  await app.listen(config.port);
  console.log(`worker ${process.pid} listening on ${config.port}`);
}

void bootstrap();
