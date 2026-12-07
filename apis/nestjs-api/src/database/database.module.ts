import { Global, Module } from '@nestjs/common';
import { Pool } from 'pg';
import { config } from '../config';

export const PG_POOL = 'PG_POOL';

// One pool per worker process: PG_POOL_MAX (10) connections each.
@Global()
@Module({
  providers: [
    { provide: PG_POOL, useFactory: () => new Pool({ connectionString: config.databaseUrl, max: config.poolMax }) },
  ],
  exports: [PG_POOL],
})
export class DatabaseModule {}
