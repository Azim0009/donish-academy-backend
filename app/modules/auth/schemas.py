"""Что приходит в /auth/* и что уходит обратно."""

from pydantic import EmailStr, Field, field_validator

from app.core.responses import CamelModel
from app.modules.users.schemas import UserOut, check_password_rules


class LoginIn(CamelModel):
    # логин сотрудника («azim» или «azim@donish.tj») или телефон ученика
    login: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=200)


class RegisterIn(CamelModel):
    name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str

    check_password = field_validator("password")(check_password_rules)


class ForgotPasswordIn(CamelModel):
    email: EmailStr


class ResetPasswordIn(CamelModel):
    token: str = Field(min_length=10)
    password: str

    check_password = field_validator("password")(check_password_rules)


class AuthResult(CamelModel):
    user: UserOut
    access_token: str


class AccessTokenOut(CamelModel):
    access_token: str
