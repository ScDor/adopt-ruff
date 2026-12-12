from __future__ import annotations

from typing import Literal, Self

from pydantic import BaseModel, PositiveInt, model_validator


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


class SyntaxLocation(BaseModel):
    column: PositiveInt
    row: PositiveInt


class SyntaxDiagnostic(BaseModel):
    cell: None
    code: Literal["invalid-syntax"] | None
    end_location: SyntaxLocation
    filename: str
    fix: None
    location: SyntaxLocation
    message: str
    noqa_row: None
    url: None

    @model_validator(mode="after")
    def validate_range(self) -> Self:
        """Reject reversed ranges while allowing zero-length diagnostics."""
        start, end = self.location, self.end_location
        if (end.row, end.column) < (start.row, start.column):
            message = "Ruff syntax range ends before it starts"
            raise ValueError(message)
        return self


class Violation(BaseModel):
    cell: None  # Notebook output is currently unsupported.
    code: str
    end_location: Location
    filename: str
    fix: Fix | None
    location: Location
    message: str
    noqa_row: int
    url: str
