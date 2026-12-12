from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class Location(BaseModel):
    column: int
    row: int


class Edit(BaseModel):
    content: str
    end_location: Location
    location: Location


class Fix(BaseModel):
    applicability: str
    edits: tuple[Edit, ...]
    message: str | None


class SyntaxDiagnostic(BaseModel):
    cell: None
    code: Literal["invalid-syntax"] | None
    end_location: Location
    filename: str
    fix: None
    location: Location
    message: str
    noqa_row: None
    url: None


class Violation(BaseModel):
    cell: None  # TODO handle notebook output
    code: str
    end_location: Location
    filename: str
    fix: Fix | None
    location: Location
    message: str
    noqa_row: int
    url: str
