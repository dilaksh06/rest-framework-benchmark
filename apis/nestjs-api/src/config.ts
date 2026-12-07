// All settings come from the environment (.env via docker compose).
function required(name: string): string {
  const v = process.env[name];
  if (!v) throw new Error(`missing environment variable ${name}`);
  return v;
}
export const config = {
  port: Number(process.env.PORT || 8080),
  workers: Number(process.env.WORKERS || 2),
  poolMax: Number(process.env.PG_POOL_MAX || 10),
  databaseUrl: required('DATABASE_URL'),
  jwtSecret: required('JWT_SECRET'),
  jwtExpiresSeconds: Number(process.env.JWT_EXPIRES_SECONDS || 3600),
  seedPasswordHash: required('SEED_PASSWORD_HASH'),
};
