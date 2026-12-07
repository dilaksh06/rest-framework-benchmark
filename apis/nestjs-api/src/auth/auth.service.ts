import { Inject, Injectable, UnauthorizedException } from '@nestjs/common';
import { JwtService } from '@nestjs/jwt';
import * as bcrypt from 'bcrypt';
import { Pool } from 'pg';
import { PG_POOL } from '../database/database.module';
import { Q4_LOGIN } from '../queries';

@Injectable()
export class AuthService {
  constructor(@Inject(PG_POOL) private readonly pool: Pool, private readonly jwt: JwtService) {}

  async login(email: string, password: string) {
    const { rows } = await this.pool.query(Q4_LOGIN, [email]);
    if (rows.length === 0 || !(await bcrypt.compare(password, rows[0].password_hash))) {
      throw new UnauthorizedException({ error: 'invalid credentials' });
    }
    const token = await this.jwt.signAsync({ sub: String(rows[0].id) });
    return { access_token: token, token_type: 'bearer' };
  }
}
