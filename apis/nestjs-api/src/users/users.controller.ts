import { Body, Controller, Get, Param, Post, Query } from '@nestjs/common';
import { BodyValidation } from '../common/body-validation.pipe';
import { PositiveIntPipe } from '../common/positive-int.pipe';
import { CreateUserDto } from './create-user.dto';
import { PAGE_SIZE, UsersService } from './users.service';

@Controller('users')
export class UsersController {
  constructor(private readonly users: UsersService) {}

  @Get(':id')
  findOne(@Param('id', new PositiveIntPipe('invalid id')) id: number) {
    return this.users.findOne(id);
  }

  @Get()
  async findPage(@Query('page', new PositiveIntPipe('invalid page', 1)) page: number) {
    return { page, limit: PAGE_SIZE, data: await this.users.findPage(page) };
  }

  @Post()   // 201 is the NestJS default for POST
  create(@Body(BodyValidation) dto: CreateUserDto) {
    return this.users.create(dto);
  }
}
