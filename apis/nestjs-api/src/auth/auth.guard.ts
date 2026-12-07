import { CanActivate, ExecutionContext, Injectable, UnauthorizedException } from '@nestjs/common';
import { JwtService } from '@nestjs/jwt';
import type { Request } from 'express';

// Guard for GET /me: "Authorization: Bearer <JWT>", HS256 only, sub = user id as string.
@Injectable()
export class AuthGuard implements CanActivate {
  constructor(private readonly jwt: JwtService) {}

  async canActivate(context: ExecutionContext): Promise<boolean> {
    const req = context.switchToHttp().getRequest<Request & { userId?: number }>();
    const h = req.headers.authorization;
    if (!h || !h.startsWith('Bearer ')) throw new UnauthorizedException({ error: 'unauthorized' });
    try {
      const payload = await this.jwt.verifyAsync<{ sub?: unknown }>(h.slice(7), { algorithms: ['HS256'] });
      const sub = payload.sub;
      if (typeof sub !== 'string' || !/^[1-9][0-9]{0,9}$/.test(sub) || Number(sub) > 2147483647) {
        throw new Error('bad sub');
      }
      req.userId = Number(sub);
      return true;
    } catch {
      throw new UnauthorizedException({ error: 'unauthorized' });
    }
  }
}
