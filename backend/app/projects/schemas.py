from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# Pressed by nobody, in every project, unless the project removes the word on purpose.
DEFAULT_NEVER_CLICK = ["delete", "remove", "deactivate", "unsubscribe", "pay", "buy", "purchase", "place order",
                       "checkout", "subscribe", "cancel subscription", "logout", "log out", "sign out"]

SLUG = r"^[a-z0-9]+(-[a-z0-9]+)*$"


class ProjectSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ai_mode: Literal["off", "text", "screens"] = "off"
    safety_mode: Literal["read_only", "full"] = "read_only"
    never_click: list[str] = Field(default_factory=lambda: list(DEFAULT_NEVER_CLICK))
    max_pages: int = Field(200, ge=1, le=10_000)
    max_minutes: int = Field(60, ge=1, le=600)
    retention_days: int = Field(30, ge=1, le=365)
    ai_budget_usd: float = Field(1.0, ge=0.05, le=50)  # per run, for proposing tests and second looks
    recording: Literal["everything", "failures"] = "everything"  # keep video + trace for every test, or only failures
    max_steps: int = Field(40, ge=1, le=1000)  # AI exploring: one AI call per step (40 web/Android, 80 TV)


class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=120)
    slug: str = Field(min_length=1, max_length=60, pattern=SLUG)
    description: str = Field("", max_length=2000)
    settings: ProjectSettings = Field(default_factory=ProjectSettings)


class ProjectUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str | None = Field(None, min_length=1, max_length=120)
    description: str | None = Field(None, max_length=2000)
    settings: ProjectSettings | None = None


class Project(BaseModel):
    id: int
    name: str
    slug: str
    description: str
    settings: ProjectSettings
    created_at: datetime
    updated_at: datetime
