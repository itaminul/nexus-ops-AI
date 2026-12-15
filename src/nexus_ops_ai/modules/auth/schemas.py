from typing import Literal
from pydantic import BaseModel, EmailStr, Field

RoleType = Literal["admin", "manager", "staff"]

# Central RBAC mapping embedded into JWTs on login
ROLE_PERMISSIONS: dict[str, list[str]] = {
    "admin": [
        "tenants:manage",
        "users:write",
        "users:read",
        "documents:write",
        "documents:read",
        "rag:query",
        "inventory:write",
        "inventory:read",
        "requisitions:approve",
    ],
    "manager": [
        "users:read",
        "documents:write",
        "documents:read",
        "rag:query",
        "inventory:write",
        "inventory:read",
        "requisitions:approve",
    ],
    "staff": [
        "documents:read",
        "rag:query",
        "inventory:read",
        "requisitions:create",
    ],
}


class TenantRegisterRequest(BaseModel):
    company_name: str = Field(..., min_length=2, max_length=120, examples=["Acme Logistics"])
    admin_email: EmailStr = Field(..., examples=["admin@acmelogistics.com"])
    admin_full_name: str = Field(..., min_length=2, max_length=120, examples=["Sarah Connor"])
    password: str = Field(..., min_length=8, examples=["StrongPass123!"])


class UserCreateRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(..., min_length=2, max_length=120)
    password: str = Field(..., min_length=8)
    role: RoleType = "staff"


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    tenant_id: str
    user_id: str
    role: str
    permissions: list[str]


class UserProfileResponse(BaseModel):
    id: str
    tenant_id: str
    email: str
    full_name: str
    role: str
    permissions: list[str]
