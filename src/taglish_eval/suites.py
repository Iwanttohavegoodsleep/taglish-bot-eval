import re
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter

Language = Literal["en", "tl-en"]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Alternatives = Annotated[list[Text], Field(min_length=1)]
SUITE_DIR = Path(__file__).with_name("suites")
if not SUITE_DIR.is_dir():
    SUITE_DIR = Path(__file__).resolve().parents[2] / "suites"


class Checks(BaseModel):
    model_config = ConfigDict(extra="forbid")
    must_mention: list[Text | Alternatives] = Field(default_factory=list)
    must_not: list[Text] = Field(default_factory=list)
    expect_language: Language | None = None


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Text
    category: Text
    language: Language
    question: Text
    checks: Checks

    @property
    def expected_language(self) -> Language:
        return self.checks.expect_language or self.language


class Suite(BaseModel):
    name: str
    cases: list[Case]


def load_suite(path: str | Path) -> Suite:
    path = Path(path)
    cases = TypeAdapter(Annotated[list[Case], Field(min_length=1)]).validate_python(
        yaml.safe_load(path.read_text(encoding="utf-8"))
    )
    seen = set()
    for case in cases:
        if case.id in seen:
            raise ValueError(f"Duplicate case ID: {case.id}")
        seen.add(case.id)
        for pattern in case.checks.must_not:
            try:
                re.compile(pattern, re.IGNORECASE)
            except re.error as exc:
                raise ValueError(
                    f"{case.id}: invalid must_not pattern {pattern!r}: {exc}"
                ) from exc
    return Suite(name=path.stem, cases=cases)
