"""Shapes of API requests and responses. Pydantic rejects bad input."""
from datetime import datetime
from typing import Annotated, Literal

from pydantic import (AfterValidator, BaseModel, ConfigDict, EmailStr, Field,
                      HttpUrl, StringConstraints, model_validator)

from .models import Role, TaskStatus

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Email = Annotated[EmailStr, AfterValidator(str.lower)]
Platform = Literal["shopify", "woocommerce", "wordpress", "other"]
Url = Annotated[HttpUrl, Field(max_length=2000)]
Goals = Annotated[str, Field(max_length=5000)]


def _fits_bcrypt(value: str) -> str:
    if len(value.encode()) > 72:  # bcrypt cannot hash more than 72 bytes
        raise ValueError("password must be at most 72 bytes")
    return value


Password = Annotated[str, Field(min_length=10), AfterValidator(_fits_bcrypt)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Output(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class RegisterIn(Input):
    email: Email
    password: Password
    full_name: Name
    organization_name: Name


class LoginIn(Input):
    email: Email
    password: Annotated[str, Field(max_length=200)]


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class OrganizationOut(BaseModel):
    id: str
    name: str
    role: Role


class MeOut(BaseModel):
    id: str
    email: str
    full_name: str
    organizations: list[OrganizationOut]


class MemberIn(Input):
    email: Email
    role: Role


class MemberOut(BaseModel):
    user_id: str
    email: str
    full_name: str
    role: Role


class BusinessIn(Input):
    name: Name
    website_url: Url
    platform: Platform
    goals: Goals = ""


class BusinessUpdate(Input):
    name: Name | None = None
    website_url: Url | None = None
    platform: Platform | None = None
    goals: Goals | None = None

    @model_validator(mode="after")
    def _no_nulls(self):
        if any(getattr(self, field) is None for field in self.model_fields_set):
            raise ValueError("fields cannot be set to null")
        return self


class BusinessOut(Output):
    id: str
    organization_id: str
    name: str
    website_url: str
    platform: str
    goals: str
    created_at: datetime


class AuditOut(Output):
    id: str
    user_id: str | None
    action: str
    details: dict
    created_at: datetime


class TaskOut(Output):
    id: str
    business_id: str
    agent: str
    kind: str | None
    title: str
    description: str
    priority: int
    status: TaskStatus
    requires_approval: bool
    attempts: int
    max_attempts: int
    result: dict | None
    error: str | None
    created_at: datetime
    finished_at: datetime | None


class ProductIn(Input):
    name: Name
    details: Annotated[str, Field(min_length=1, max_length=1000)]


class ProductDescriptionsIn(Input):
    products: Annotated[list[ProductIn], Field(min_length=1, max_length=5)]


class SocialCalendarIn(Input):
    days: Annotated[int, Field(ge=1, le=14)] = 7
    platform: Literal["facebook", "instagram", "both"] = "both"
    topics: Annotated[list[Annotated[str, Field(min_length=1, max_length=200)]],
                      Field(max_length=5)] = []


class CompetitorCompareIn(Input):
    competitor_urls: Annotated[list[Url], Field(min_length=1, max_length=3)]


class AdsProposalIn(Input):
    platform: Literal["facebook", "instagram", "google"]
    monthly_budget: Annotated[int, Field(ge=1, le=10_000_000)]
    currency: Annotated[str, StringConstraints(pattern=r"^[A-Za-z]{3}$", to_upper=True)]
    goal: Annotated[str, Field(max_length=300)] = ""
    topics: Annotated[list[Annotated[str, Field(min_length=1, max_length=200)]],
                      Field(max_length=5)] = []


class SiteAuditIn(Input):
    max_pages: Annotated[int, Field(ge=2, le=10)] = 5


class UsageLine(BaseModel):
    provider: str
    model: str
    calls: int
    tokens_in: int
    tokens_out: int
    cost_usd: float


class UsageOut(BaseModel):
    month_start: datetime
    budget_usd: float
    spent_usd: float
    remaining_usd: float
    by_model: list[UsageLine]


class BudgetIn(Input):
    monthly_budget_usd: Annotated[float, Field(ge=0, le=100000)]
