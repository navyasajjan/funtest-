from datetime import datetime
from ipaddress import ip_address
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def check_base_url(v: str) -> str:
    """https for real sites; plain http only for this machine (demo sites, local builds). No credentials in it."""
    u = urlsplit(v.strip())
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError("must be a full http(s) address, like https://example.com")
    if u.username or u.password:
        raise ValueError("put logins in the login settings, never in the address")
    local = u.hostname in LOCAL_HOSTS or (_is_ip(u.hostname) and ip_address(u.hostname).is_loopback)
    if u.scheme == "http" and not local:
        raise ValueError("use https (plain http is allowed only for localhost)")
    return v.strip()


def _is_ip(h: str) -> bool:
    try:
        ip_address(h)
        return True
    except ValueError:
        return False


class EnvironmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field("staging", min_length=1, max_length=40)
    base_url: str = Field(max_length=2000)
    mode: Literal["read_only", "full"] = "read_only"

    @field_validator("base_url")
    @classmethod
    def _url(cls, v: str) -> str:
        return check_base_url(v)


class EnvironmentApprove(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    note: str = Field(min_length=5, max_length=1000, description="Where the platform team's written OK is")


class Environment(BaseModel):
    id: int
    app_id: int
    name: str
    base_url: str
    mode: str
    approved: bool
    approved_note: str | None
    created_at: datetime
    package: str | None = None
    apk_size: int | None = None


class AppCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    kind: Literal["web"] = "web"  # android arrives in Phase 5
    name: str = Field(min_length=1, max_length=120)
    description: str = Field("", max_length=2000)
    environment: EnvironmentCreate


class App(BaseModel):
    id: int
    project_id: int
    kind: str
    name: str
    description: str
    created_at: datetime
    environments: list[Environment] = []
