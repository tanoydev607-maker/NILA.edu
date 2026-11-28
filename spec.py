"""Pydantic schema for NILA.edu LessonSpec and Manim blocks."""

from __future__ import annotations

import re
from typing import Annotated, Literal, Optional, Union

from pydantic import BaseModel, Field, field_validator, model_validator

from app.render.safe_expr import UnsafeExpressionError, compile_safe_expr

HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


class _BaseBlock(BaseModel):
    narration: str = Field(min_length=10, max_length=2500)


class TitleBlock(_BaseBlock):
    type: Literal["title"]
    title: str = Field(min_length=1, max_length=120)
    subtitle: str = Field(default="", max_length=200)


class BulletsBlock(_BaseBlock):
    type: Literal["bullets"]
    heading: str = Field(min_length=1, max_length=120)
    items: list[str] = Field(min_length=1, max_length=6)


class EquationBlock(_BaseBlock):
    type: Literal["equation"]
    lines: list[str] = Field(min_length=1, max_length=4)
    highlight: Optional[int] = Field(default=None, ge=0, le=3)

    @model_validator(mode="after")
    def _check_highlight(self) -> "EquationBlock":
        if self.highlight is not None and self.highlight >= len(self.lines):
            raise ValueError("highlight index out of range for lines")
        return self


class GraphBlock(_BaseBlock):
    type: Literal["graph"]
    expression: str = Field(min_length=1, max_length=160)
    x_range: tuple[float, float] = (-5.0, 5.0)
    y_range: tuple[float, float] = (-5.0, 5.0)
    label: str = Field(default="", max_length=120)

    @model_validator(mode="after")
    def _check_expr(self) -> "GraphBlock":
        if self.x_range[1] <= self.x_range[0]:
            raise ValueError("x_range max must be greater than min")
        if self.y_range[1] <= self.y_range[0]:
            raise ValueError("y_range max must be greater than min")
        try:
            compile_safe_expr(self.expression, self.x_range)
        except UnsafeExpressionError as exc:
            raise ValueError(str(exc)) from exc
        return self


class NumberLineBlock(_BaseBlock):
    type: Literal["number_line"]
    min: float = -5.0
    max: float = 5.0
    points: list[float] = Field(default_factory=list, max_length=10)

    @model_validator(mode="after")
    def _check_bounds(self) -> "NumberLineBlock":
        if self.max <= self.min:
            raise ValueError("number_line max must be greater than min")
        return self


class BarChartBlock(_BaseBlock):
    type: Literal["bar_chart"]
    labels: list[str] = Field(min_length=1, max_length=8)
    values: list[float] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def _check_lengths(self) -> "BarChartBlock":
        if len(self.labels) != len(self.values):
            raise ValueError("labels and values must have identical length")
        return self


class FlowBlock(_BaseBlock):
    type: Literal["flow"]
    nodes: list[str] = Field(min_length=1, max_length=8)
    edges: list[tuple[int, int]] = Field(default_factory=list, max_length=16)

    @model_validator(mode="after")
    def _check_edges(self) -> "FlowBlock":
        n = len(self.nodes)
        for u, v in self.edges:
            if u < 0 or u >= n or v < 0 or v >= n:
                raise ValueError(f"flow edge ({u}, {v}) out of node bounds")
        return self


class SummaryBlock(_BaseBlock):
    type: Literal["summary"]
    text: str = Field(min_length=2, max_length=400)


LessonBlock = Annotated[
    Union[
        TitleBlock,
        BulletsBlock,
        EquationBlock,
        GraphBlock,
        NumberLineBlock,
        BarChartBlock,
        FlowBlock,
        SummaryBlock,
    ],
    Field(discriminator="type"),
]


class LessonSpec(BaseModel):
    title: str = Field(min_length=2, max_length=160)
    theme: str = Field(default="#6366F1")
    style: Literal["manim", "lowpoly"] = "manim"
    blocks: list[LessonBlock] = Field(min_length=1, max_length=120)

    @field_validator("theme")
    @classmethod
    def _validate_theme(cls, v: str) -> str:
        if not HEX_COLOR_RE.match(v.strip()):
            raise ValueError("theme must be a 6-digit hex color like #6366F1")
        return v.strip()
