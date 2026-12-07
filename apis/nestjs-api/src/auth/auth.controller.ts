import { Body, Controller, Get, HttpCode, Post, Req, UseGuards } from '@nestjs/common';
import { BodyValidation } from '../common/body-validation.pipe';
import { UsersService } from '../users/users.service';
import { AuthGuard } from './auth.guard';
import { AuthService } from './auth.service';
import { LoginDto } from './login.dto';

@Controller()
export class AuthController {
  constructor(private readonly auth: AuthService, private readonly users: UsersService) {}

  @Post('login')
  @HttpCode(200)
  login(@Body(BodyValidation) dto: LoginDto) {
    return this.auth.login(dto.email, dto.password);
  }

  @Get('me')
  @UseGuards(AuthGuard)
  me(@Req() req: { userId: number }) {
    return this.users.findOne(req.userId);
  }
}
