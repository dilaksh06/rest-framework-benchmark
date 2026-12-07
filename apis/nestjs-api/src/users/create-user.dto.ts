import { Transform } from 'class-transformer';
import { IsEmail, IsInt, IsString, Length, Max, MaxLength, Min } from 'class-validator';

export class CreateUserDto {
  @Transform(({ value }) => (typeof value === 'string' ? value.trim() : value))
  @IsString()
  @Length(1, 100)
  name: string;

  @IsString()
  @MaxLength(255)
  @IsEmail()
  email: string;

  @IsInt()
  @Min(0)
  @Max(150)
  age: number;
}
