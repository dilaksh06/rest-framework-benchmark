from typing import Annotated

from email_validator import EmailNotValidError, validate_email
from pydantic import AfterValidator, BaseModel, Field, StrictInt, StrictStr, StringConstraints


def _check_email(value: str) -> str:
    # Syntax check only (no DNS lookup); the address is stored exactly as sent.
    try:
        validate_email(value, check_deliverability=False)
    except EmailNotValidError as exc:
        raise ValueError("invalid email") from exc
    return value


Email = Annotated[StrictStr, StringConstraints(max_length=255), AfterValidator(_check_email)]


class CreateUser(BaseModel):
    # unknown fields are ignored (pydantic default)
    name: Annotated[StrictStr, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    email: Email
    age: Annotated[StrictInt, Field(ge=0, le=150)]


class Login(BaseModel):
    email: Email
    password: Annotated[StrictStr, StringConstraints(min_length=1)]


class User(BaseModel):
    id: int
    name: str
    email: str
    age: int
    created_at: str


class UserPage(BaseModel):
    page: int
    limit: int
    data: list[User]


class Token(BaseModel):
    access_token: str
    token_type: str
