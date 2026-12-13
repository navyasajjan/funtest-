from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

RunState = Literal["queued", "running", "waiting_otp", "done", "aborted", "error"]


class RunCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: str = Field(min_length=1, max_length=40)
    params: dict[str, Any] = Field(default_factory=dict)
    environment_id: int | None = None


class Run(BaseModel):
    id: int
    project_id: int
    kind: str
    environment_id: int | None
    state: RunState
    params: dict[str, Any]
    progress_done: int
    progress_total: int
    abort_requested: bool
    paused: bool = False
    error: str | None
    created_at: datetime
    claimed_at: datetime | None
    ended_at: datetime | None


class HelpAnswer(BaseModel):
    """What a person says to press on a screen the run is stuck on: an element id from the prompt, or its words."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    answer: str = Field(min_length=1, max_length=200)


class OtpCode(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    # plain str: pydantic cannot apply a pattern to SecretStr. Request bodies are never logged, and codes expire in minutes.
    code: str = Field(min_length=4, max_length=10, pattern=r"^[0-9A-Za-z]+$")


class RunEvent(BaseModel):
    id: int
    type: str
    payload: dict[str, Any]
    at: datetime
