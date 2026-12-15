import re
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from nexus_ops_ai.core import TokenPayload, get_current_user, get_db, require_permission
from nexus_ops_ai.core.security import create_access_token, hash_password, verify_password
from nexus_ops_ai.modules.auth.models import Tenant, User
from nexus_ops_ai.modules.auth.schemas import (
    ROLE_PERMISSIONS,
    TenantRegisterRequest,
    TokenResponse,
    UserCreateRequest,
    UserProfileResponse,
)

router = APIRouter()


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", name.strip().lower()).strip("-")
    return slug or "tenant"


@router.post(
    "/register-tenant",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
)
async def register_tenant(
    payload: TenantRegisterRequest,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    """
    Onboards a new organization (Tenant) and its initial Admin user,
    returning an active JWT immediately.
    """
    existing_user = await db.scalar(select(User).where(User.email == payload.admin_email))
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this email already exists.",
        )

    slug = _slugify(payload.company_name)
    existing_tenant = await db.scalar(select(Tenant).where(Tenant.slug == slug))
    if existing_tenant:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An organization with this name already exists.",
        )

    tenant = Tenant(name=payload.company_name, slug=slug)
    db.add(tenant)
    await db.flush()  # Populate tenant.id before creating the admin user

    admin_user = User(
        tenant_id=tenant.id,
        email=payload.admin_email,
        full_name=payload.admin_full_name,
        hashed_password=hash_password(payload.password),
        role="admin",
    )
    db.add(admin_user)
    await db.commit()
    await db.refresh(admin_user)

    permissions = ROLE_PERMISSIONS["admin"]
    access_token = create_access_token(
        data={
            "sub": admin_user.id,
            "tenant_id": tenant.id,
            "role": admin_user.role,
            "permissions": permissions,
        }
    )

    return TokenResponse(
        access_token=access_token,
        tenant_id=tenant.id,
        user_id=admin_user.id,
        role=admin_user.role,
        permissions=permissions,
    )


@router.post("/login", response_model=TokenResponse)
async def login(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    """
    OAuth2-compatible login endpoint (works directly with FastAPI Swagger 'Authorize' button).
    Pass user email into the 'username' field.
    """
    user = await db.scalar(select(User).where(User.email == form_data.username))
    if not user or not verify_password(form_data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive.",
        )

    permissions = ROLE_PERMISSIONS.get(user.role, [])
    access_token = create_access_token(
        data={
            "sub": user.id,
            "tenant_id": user.tenant_id,
            "role": user.role,
            "permissions": permissions,
        }
    )

    return TokenResponse(
        access_token=access_token,
        tenant_id=user.tenant_id,
        user_id=user.id,
        role=user.role,
        permissions=permissions,
    )


@router.post(
    "/users",
    response_model=UserProfileResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_tenant_user(
    payload: UserCreateRequest,
    current_user: TokenPayload = Depends(require_permission("users:write")),
    db: AsyncSession = Depends(get_db),
) -> UserProfileResponse:
    """Allows a Tenant Admin to add managers or staff to their own organization."""
    existing = await db.scalar(select(User).where(User.email == payload.email))
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email is already registered.",
        )

    new_user = User(
        tenant_id=current_user.tenant_id,
        email=payload.email,
        full_name=payload.full_name,
        hashed_password=hash_password(payload.password),
        role=payload.role,
    )
    db.add(new_user)
    await db.commit()
    await db.refresh(new_user)

    return UserProfileResponse(
        id=new_user.id,
        tenant_id=new_user.tenant_id,
        email=new_user.email,
        full_name=new_user.full_name,
        role=new_user.role,
        permissions=ROLE_PERMISSIONS.get(new_user.role, []),
    )


@router.get("/me", response_model=UserProfileResponse)
async def get_my_profile(
    current_user: TokenPayload = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserProfileResponse:
    """Returns the decoded tenant context, role, and active RBAC permissions."""
    user = await db.scalar(
        select(User).where(
            User.id == current_user.sub,
            User.tenant_id == current_user.tenant_id,
        )
    )
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    return UserProfileResponse(
        id=user.id,
        tenant_id=user.tenant_id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        permissions=current_user.permissions,
    )
