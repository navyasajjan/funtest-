from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator

from app.apps.schemas import check_base_url
from app.engine.totp import valid_secret


class LoginSave(BaseModel):
    """What a person enters. SecretStr keeps the password and secret out of reprs, logs and error messages."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    login_url: str = Field(max_length=2000)
    username: str = Field(min_length=1, max_length=200)
    password: SecretStr | None = Field(None, min_length=1, max_length=500)  # None: the site only sends a code, or keep the saved one
    otp_method: Literal["none", "manual", "totp"] = "none"
    otp_secret: SecretStr | None = Field(None, max_length=200)
    # words on buttons/options to press, in order, before the form shows (a pop-up, an "Email" tab)
    before_clicks: list[Annotated[str, Field(min_length=1, max_length=100)]] = Field(default_factory=list, max_length=10)

    @field_validator("login_url")
    @classmethod
    def _url(cls, v: str) -> str:
        return check_base_url(v)

    @model_validator(mode="after")
    def _secret_when_totp(self) -> "LoginSave":
        if self.otp_method == "totp":
            if not self.otp_secret or not valid_secret(self.otp_secret.get_secret_value()):
                raise ValueError("an authenticator secret (base32, as shown when the site set up 2-step login) is needed")
        elif self.otp_secret is not None:
            raise ValueError("an authenticator secret is only used with otp_method 'totp'")
        return self


class LoginInfo(BaseModel):
    """What the API shows back: never the password, never the secret."""
    login_url: str
    username: str
    otp_method: str
    password_set: bool
    before_clicks: list[str]
    session_saved_at: datetime | None
    updated_at: datetime
