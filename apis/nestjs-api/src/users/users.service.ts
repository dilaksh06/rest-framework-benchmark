import { ConflictException, Inject, Injectable, NotFoundException } from '@nestjs/common';
import { DatabaseError, Pool } from 'pg';
import { PG_POOL } from '../database/database.module';
import { config } from '../config';
import { Q1_GET_USER, Q2_LIST_USERS, Q3_INSERT_USER } from '../queries';
import { CreateUserDto } from './create-user.dto';

export const PAGE_SIZE = 50;

@Injectable()
export class UsersService {
  constructor(@Inject(PG_POOL) private readonly pool: Pool) {}

  async findOne(id: number) {
    const { rows } = await this.pool.query(Q1_GET_USER, [id]);
    if (rows.length === 0) throw new NotFoundException({ error: 'user not found' });
    return rows[0];
  }

  async findPage(page: number) {
    const { rows } = await this.pool.query(Q2_LIST_USERS, [PAGE_SIZE, (page - 1) * PAGE_SIZE]);
    return rows;
  }

  async create(dto: CreateUserDto) {
    try {
      const { rows } = await this.pool.query(Q3_INSERT_USER, [dto.name, dto.email, dto.age, config.seedPasswordHash]);
      return rows[0];
    } catch (err) {
      if (err instanceof DatabaseError && err.code === '23505') {
        throw new ConflictException({ error: 'email already exists' });
      }
      throw err;
    }
  }
}
