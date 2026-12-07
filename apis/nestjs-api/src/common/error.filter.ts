import { ArgumentsHost, Catch, ExceptionFilter, HttpException, Logger } from '@nestjs/common';
import type { Response } from 'express';

// Every error body is {"error":"<message>"} (API_CONTRACT.md).
// Errors thrown by our own code already carry that body; errors created by
// the framework (unknown route, malformed JSON) get the contract message.
const DEFAULT_MESSAGE: Record<number, string> = {
  400: 'invalid request body',
  401: 'unauthorized',
  404: 'not found',
};

@Catch()
export class ErrorFilter implements ExceptionFilter {
  private readonly logger = new Logger('ErrorFilter');

  catch(exception: unknown, host: ArgumentsHost) {
    const res = host.switchToHttp().getResponse<Response>();
    if (exception instanceof HttpException) {
      const status = exception.getStatus();
      const body = exception.getResponse() as Record<string, unknown>;
      if (typeof body === 'object' && body !== null && Object.keys(body).length === 1 && typeof body.error === 'string') {
        res.status(status).json(body);
      } else {
        res.status(status).json({ error: DEFAULT_MESSAGE[status] ?? 'internal error' });
      }
      return;
    }
    this.logger.error(exception);
    res.status(500).json({ error: 'internal error' });
  }
}
