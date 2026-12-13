"""What a person may write into a test case. Strict: unknown fields and unknown actions are refused."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

KEYS = Literal["Enter", "Tab", "Escape", "ArrowDown", "ArrowUp", "Space"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Locator(Strict):
    testid: str | None = Field(None, max_length=200)
    role: Literal["link", "button", "tab", "searchbox"] | None = None
    name: str | None = Field(None, max_length=200)
    css: str | None = Field(None, max_length=500)

    @model_validator(mode="after")
    def _something_to_find(self) -> "Locator":
        if not (self.testid or self.css or (self.role and self.name)):
            raise ValueError("give a testid, a css selector, or a role with a name")
        return self


class Goto(Strict):
    do: Literal["goto"]
    url: str = Field(max_length=2000)


class Click(Strict):
    do: Literal["click"]
    target: Locator


class Fill(Strict):
    do: Literal["fill"]
    target: Locator
    value: str = Field(max_length=1000)


class Press(Strict):
    do: Literal["press"]
    target: Locator
    key: KEYS


Step = Annotated[Goto | Click | Fill | Press, Field(discriminator="do")]


class Expected(Strict):
    status_ok: bool | None = None
    url_template: str | None = Field(None, max_length=500)
    tab_selected: Locator | None = None
    dom_changes: bool | None = None
    text_contains: str | None = Field(None, min_length=1, max_length=500)


Suite = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]{0,29}$")]


class CaseUpdate(Strict):
    title: str | None = Field(None, min_length=1, max_length=300)
    status: Literal["active", "disabled"] | None = None  # enable, disable, or release from quarantine
    priority: int | None = Field(None, ge=1, le=3)
    suites: list[Suite] | None = Field(None, max_length=10)
    steps: list[Step] | None = Field(None, min_length=1, max_length=50)
    expected: Expected | None = None

    @model_validator(mode="after")
    def _first_step_opens_a_page(self) -> "CaseUpdate":
        if self.steps is not None and self.steps[0].do != "goto":
            raise ValueError("the first step must open a page (do: goto)")
        return self


class CaseCreate(Strict):
    title: str = Field(min_length=1, max_length=300)
    priority: int = Field(2, ge=1, le=3)
    suites: list[Suite] = Field(default_factory=lambda: ["regression"], max_length=10)
    steps: list[Step] = Field(min_length=1, max_length=50)
    expected: Expected = Field(default_factory=Expected)

    @model_validator(mode="after")
    def _first_step_opens_a_page(self) -> "CaseCreate":
        if self.steps[0].do != "goto":
            raise ValueError("the first step must open a page (do: goto)")
        return self
