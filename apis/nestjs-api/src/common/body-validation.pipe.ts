import { BadRequestException, ValidationPipe } from '@nestjs/common';

// Validation for request bodies (DTOs). Applied with @Body(BodyValidation) instead
// of globally: a global ValidationPipe with transform:true would convert the
// :id / page parameters to numbers before PositiveIntPipe can check their text.
export const BodyValidation = new ValidationPipe({
  transform: true,          // DTO instances (applies the name trim)
  whitelist: true,          // unknown fields are ignored
  exceptionFactory: () => new BadRequestException({ error: 'invalid request body' }),
});
