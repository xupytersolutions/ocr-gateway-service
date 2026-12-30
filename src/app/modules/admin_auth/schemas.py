from pydantic import BaseModel, EmailStr, Field


class BootstrapRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=200)
    bootstrap_token: str = Field(min_length=1)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class AdminOut(BaseModel):
    id: str
    email: EmailStr


class SessionOut(BaseModel):
    data: AdminOut
    meta: dict[str, str]
