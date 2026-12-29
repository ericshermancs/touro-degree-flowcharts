"""Pydantic schemas for LCM courses and degree programs."""

from __future__ import annotations

from pathlib import Path
from typing import Literal, Union

import yaml
from pydantic import BaseModel, Field


class AnyOfExpr(BaseModel):
    any_of: list[PrereqExpr]


class AllOfExpr(BaseModel):
    all_of: list[PrereqExpr]


PrereqExpr = Union[str, AnyOfExpr, AllOfExpr]
AnyOfExpr.model_rebuild()
AllOfExpr.model_rebuild()


class Course(BaseModel):
    code: str
    title: str
    short_title: str = ""
    credits: float
    department: str
    offering: str = "Varies"
    description: str = ""
    prereqs: list[PrereqExpr] = Field(default_factory=list)
    coreqs: list[PrereqExpr] = Field(default_factory=list)
    prereq_raw: str = ""
    coreq_raw: str = ""
    notes: str = ""
    catalog_page: int | None = None

    def display_title(self, max_len: int = 28) -> str:
        t = self.short_title or self.title
        if len(t) <= max_len:
            return t
        return t[: max_len - 1].rstrip() + "…"


class ChoiceNode(BaseModel):
    """Represents an 'A or B' box in the flowchart."""

    label: str = ""
    any_of: list[str]
    credits_override: float | None = None


class CognateGroup(BaseModel):
    """Top-right box of non-major/track alternatives (like QC's science box)."""

    title: str = ""
    options: list[str]


class ElectiveGroup(BaseModel):
    label: str
    count: int | None = None
    credits: float | None = None
    courses: list[str] = Field(default_factory=list)
    footnote: str = ""


class LayoutHints(BaseModel):
    """Optional manual placement hints for fine-tuning flowchart layout."""

    tiers: dict[str, int] = Field(default_factory=dict)
    transitive_reduction: bool = True
    max_cols: int = 7
    box_width: int = 136
    box_height: int = 52
    font_scale: float = 1.0


class Program(BaseModel):
    id: str
    title: str
    subtitle: str = "and Prerequisite Structure"
    degree_code: str
    degree_type: str = ""
    program_type: Literal["major", "minor", "honors", "track", "core"]
    department: str
    total_credits: float | None = None
    required_credits: float | None = None
    residency_note: str = ""
    grade_note: str = ""
    source: str = "2025-2026 LCM Catalog"
    source_url: str = ""
    external_prereqs: list[str] = Field(default_factory=list)
    cognate_groups: list[CognateGroup] = Field(default_factory=list)
    required: list[Union[str, ChoiceNode]] = Field(default_factory=list)
    electives: list[ElectiveGroup] = Field(default_factory=list)
    footnotes: list[str] = Field(default_factory=list)
    notes: str = ""
    layout: LayoutHints = Field(default_factory=LayoutHints)


def load_courses(path: Path) -> dict[str, Course]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    courses: dict[str, Course] = {}
    for code, data in raw.items():
        if isinstance(data, dict):
            data = dict(data)
            data.setdefault("code", code)
            courses[code] = Course.model_validate(data)
    return courses


def load_program(path: Path) -> Program:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return Program.model_validate(raw)


def load_all_programs(programs_dir: Path) -> list[Program]:
    programs: list[Program] = []
    for p in sorted(programs_dir.glob("*.yaml")):
        programs.append(load_program(p))
    return programs


def extract_prereq_codes(expr: PrereqExpr) -> set[str]:
    """Extract all course codes referenced inside a PrereqExpr."""
    import re

    code_re = re.compile(r"^[A-Z]{2,4}\s+\d{3}[A-Z]?$")
    out: set[str] = set()
    if isinstance(expr, str):
        if code_re.match(expr.strip()):
            out.add(expr.strip())
    elif isinstance(expr, AnyOfExpr):
        for item in expr.any_of:
            out |= extract_prereq_codes(item)
    elif isinstance(expr, AllOfExpr):
        for item in expr.all_of:
            out |= extract_prereq_codes(item)
    return out
