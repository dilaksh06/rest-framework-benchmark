import { BadRequestException, PipeTransform } from '@nestjs/common';

const INT4_MAX = 2147483647;

// Positive integer in path/query: digits only, 1..2147483647 (PostgreSQL integer).
// "optionalDefault" is used when the parameter is absent (page -> 1).
export class PositiveIntPipe implements PipeTransform<string | undefined, number> {
  constructor(private readonly message: string, private readonly optionalDefault?: number) {}

  transform(value: string | undefined): number {
    if (value === undefined && this.optionalDefault !== undefined) return this.optionalDefault;
    if (typeof value !== 'string' || !/^[1-9][0-9]{0,9}$/.test(value)) {
      throw new BadRequestException({ error: this.message });
    }
    const n = Number(value);
    if (n > INT4_MAX) throw new BadRequestException({ error: this.message });
    return n;
  }
}
