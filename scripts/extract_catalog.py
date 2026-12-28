"""Extract course descriptions, credits, offerings, and prereqs/coreqs from Lander_College_Catalog.pdf."""

from __future__ import annotations

import re
from pathlib import Path

import yaml
from pypdf import PdfReader

PDF_PATH = Path("sources/Lander_College_Catalog.pdf")
OUT_COURSES = Path("data/courses.yaml")
OUT_WARNINGS = Path("data/extraction_warnings.md")

# Course descriptions span catalog pp. 125–182 => PDF pages 135–192 (0-indexed: 134..192)
DESC_START_PDF_PAGE = 135
DESC_END_PDF_PAGE = 192

HEADER_RE = re.compile(
    r"^(?P<code>[A-Z]{3,4})\s+(?P<num>\d{3}[A-Z]?)\s+"
    r"(?P<title>.+?)\s*"
    r"(?:\((?P<offering>[^)]+)\))?\s*$",
)
CODE_RE = re.compile(r"\b([A-Z]{3,4})\s+(\d{3}[A-Z]?)\b")
CREDITS_RE = re.compile(r"(\d+(?:\.\d+)?)\s*credits?\b", re.IGNORECASE)
PREREQ_RE = re.compile(
    r"Pre[\s-]?requisites?(?:\s+or\s+corequisites?)?\s*:\s*([^.]+?)\.",
    re.IGNORECASE,
)
COREQ_RE = re.compile(
    r"Co[\s-]?requisites?\s*:\s*([^.]+?)\.",
    re.IGNORECASE,
)
PREREQ_OR_COREQ_RE = re.compile(
    r"Pre[\s-]?requisite\s+or\s+corequisite\s*:\s*([^.]+?)\.",
    re.IGNORECASE,
)

# Headings that delimit departments / non-course sections
SECTION_HEADERS = {
    "BIOLOGY",
    "THE ARTS",
    "COMMUNICATION SCIENCES AND DISORDERS",
    "COMMUNICATIONS AND THE MEDIA",
    "CHEMISTRY AND PHYSICS",
    "ACCOUNTING",
    "ECONOMICS",
    "FINANCE",
    "MARKETING",
    "MANAGEMENT",
    "LONG-TERM CARE ADMINISTRATION",
    "EDUCATION",
    "HISTORY",
    "HUMANITIES",
    "INTERDISCIPLINARY STUDIES",
    "JUDAIC STUDIES",
    "ENGLISH LANGUAGE AND LITERATURE",
    "FRENCH LANGUAGE AND LITERATURE",
    "HEBREW LANGUAGE AND LITERATURE",
    "SPANISH LANGUAGE",
    "YIDDISH LANGUAGE",
    "MATHEMATICS",
    "DIGITAL MULTIMEDIA DESIGN",
    "COMPUTER SCIENCE",
    "PHYSICAL EDUCATION",
    "PHILOSOPHY",
    "POLITICAL SCIENCE",
    "PSYCHOLOGY",
    "SOCIOLOGY",
}

OFFERING_KEYWORDS = (
    "fall",
    "spring",
    "summer",
    "annual",
    "bi-annual",
    "biannual",
    "upon request",
    "every",
    "alternate",
    "occasionally",
    "varies",
    "on demand",
    "offered",
    "both semesters",
)

SHORT_TITLE_REPLACEMENTS = [
    ("Introduction to ", "Intro to "),
    ("Principles of ", "Principles of "),
    ("Fundamentals of ", "Fund. of "),
    ("Management ", "Mgmt "),
    ("Administration", "Admin"),
    ("Development", "Dev"),
    ("Programming", "Prog"),
    ("Applications", "Apps"),
    ("International ", "Int'l "),
    ("Accounting", "Acct"),
    ("Intermediate ", "Interm. "),
    ("Advanced ", "Adv. "),
    ("Laboratory", "Lab"),
    ("Psychology", "Psych"),
    ("Mathematics", "Math"),
    ("Government", "Gov't"),
    ("Contemporary ", "Contemp. "),
    ("Organization", "Org"),
    ("Communication", "Comm"),
    ("Information ", "Info "),
]


def make_short_title(title: str, max_len: int = 30) -> str:
    t = title.strip()
    t = re.sub(r"\s*\(for [^)]+\)", "", t, flags=re.IGNORECASE)
    if len(t) <= max_len:
        return t
    for old, new in SHORT_TITLE_REPLACEMENTS:
        t = t.replace(old, new)
        if len(t) <= max_len:
            return t
    return t


def normalize_offering(raw: str | None) -> str:
    if not raw:
        return "Varies"
    s = re.sub(r"\s+", " ", raw).strip()
    if any(k in s.lower() for k in OFFERING_KEYWORDS):
        return s.title()
    return "Varies"


def parse_req_clause(clause: str) -> tuple[list, list[str]]:
    """Parse a prereq/coreq clause into structured expressions + warnings."""
    warnings: list[str] = []
    if not clause:
        return [], warnings
    cleaned = re.sub(r"\s+", " ", clause).strip()
    cleaned = re.sub(r"\s*\.\s*\d+(?:\.\d+)?\s*credits?.*$", "", cleaned, flags=re.I).strip()
    if cleaned.lower() in {"none", "none.", "n/a"}:
        return [], warnings

    # Split top-level by 'and', ';', or ',' (conservatively keeping 'or' groups together)
    exprs: list = []
    # Normalize "MCON 141, 232" -> "MCON 141, MCON 232"
    last_dept = None
    tokens = re.split(r"\s*(?:;|,(?!\s*(?:or|and)\b)|\band\b)\s*", cleaned, flags=re.IGNORECASE)
    for tok in tokens:
        tok = tok.strip(" ,.;")
        if not tok:
            continue
        if re.search(r"\bor\b", tok, flags=re.IGNORECASE):
            # Build an any_of group if it contains course codes
            parts = [p.strip() for p in re.split(r"\bor\b", tok, flags=re.IGNORECASE) if p.strip()]
            group: list[str] = []
            for p in parts:
                m = CODE_RE.search(p)
                if m:
                    last_dept = m.group(1)
                    group.append(f"{m.group(1)} {m.group(2)}")
                elif last_dept and re.match(r"^\d{3}[A-Z]?$", p):
                    group.append(f"{last_dept} {p}")
                elif re.search(r"exam|placement|permission|approval|standing|equivalent", p, re.I):
                    group.append(p.rstrip("."))
                else:
                    group.append(p.rstrip("."))
                    warnings.append(f"Unparsed OR item '{p}' in '{cleaned}'")
            if len(group) == 1:
                exprs.append(group[0])
            elif len(group) > 1:
                exprs.append({"any_of": group})
        else:
            m = CODE_RE.search(tok)
            if m:
                last_dept = m.group(1)
                exprs.append(f"{m.group(1)} {m.group(2)}")
            elif last_dept and re.match(r"^\d{3}[A-Z]?$", tok.split(".")[0].strip()):
                exprs.append(f"{last_dept} {tok.split('.')[0].strip()}")
            elif re.search(r"permission|approval|exam|placement|standing|senior|junior|major|none|upper", tok, re.I):
                if "none" not in tok.lower():
                    exprs.append(tok.rstrip("."))
            else:
                warnings.append(f"Unparsed requirement '{tok}' in '{cleaned}'")
    return exprs, warnings


def extract_courses_from_pdf(pdf_path: Path) -> tuple[dict[str, dict], list[str]]:
    reader = PdfReader(str(pdf_path))
    courses: dict[str, dict] = {}
    warnings: list[str] = []

    course_start_re = re.compile(
        r"^([A-Z]{3,4})\s+(\d{3}[A-Z]?)\s+(.+)$"
    )

    entries: list[tuple[str, str, int, list[str]]] = []
    cur_code: str | None = None
    cur_header: str = ""
    cur_page: int = 0
    cur_lines: list[str] = []

    def flush():
        if cur_code:
            entries.append((cur_code, cur_header, cur_page, list(cur_lines)))

    for pdf_page_num in range(DESC_START_PDF_PAGE, min(DESC_END_PDF_PAGE, len(reader.pages)) + 1):
        catalog_page = pdf_page_num - 10
        text = reader.pages[pdf_page_num - 1].extract_text() or ""
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        for ln in lines:
            # Skip lone page numbers
            if re.match(r"^\d{1,3}$", ln):
                continue
            if ln in SECTION_HEADERS:
                flush()
                cur_code = None
                cur_lines = []
                continue
            m = course_start_re.match(ln)
            if m:
                dept, num, rest = m.group(1), m.group(2), m.group(3)
                # Filter out false positives like "HISN 101 was..."
                if rest and rest[0].isupper() and len(dept) in (3, 4):
                    flush()
                    cur_code = f"{dept} {num}"
                    cur_header = rest
                    cur_page = catalog_page
                    cur_lines = []
                    continue
            if cur_code:
                cur_lines.append(ln)
    flush()

    for code, header_rest, cat_page, body_lines in entries:
        # Join wrapped title/offering if the first body line looks like an offering or title continuation
        full_header = header_rest
        desc_start = 0
        # Often "(Fall)" wraps to next line
        if body_lines and "(" in header_rest and ")" not in header_rest:
            full_header += " " + body_lines[0]
            desc_start = 1
        elif body_lines and body_lines[0].startswith("(") and body_lines[0].endswith(")"):
            full_header += " " + body_lines[0]
            desc_start = 1
        elif body_lines and re.match(r"^[A-Z][^.]*\((?:Fall|Spring|Summer|Annual|Bi-?Annual|Upon Request)", body_lines[0], re.I):
            full_header += " " + body_lines[0]
            desc_start = 1

        offering = None
        m_off = re.search(r"\(([^)]+)\)\s*$", full_header)
        if m_off and any(k in m_off.group(1).lower() for k in OFFERING_KEYWORDS):
            offering = m_off.group(1)
            title = full_header[: m_off.start()].strip()
        else:
            title = full_header.strip()

        title = re.sub(r"\s+", " ", title).strip(" .")
        body = " ".join(body_lines[desc_start:])
        body = re.sub(r"-\s+", "", body)
        body = re.sub(r"\s+", " ", body).strip()

        # Credits: take the last match in body (usually "3 credits.")
        cred_matches = list(CREDITS_RE.finditer(body))
        credits = float(cred_matches[-1].group(1)) if cred_matches else 3.0
        if not cred_matches:
            warnings.append(f"{code} (p.{cat_page}): No credit value found; defaulted to 3.0")

        prereq_raw = ""
        coreq_raw = ""
        prereqs: list = []
        coreqs: list = []

        # Check "Prerequisite or corequisite:" first
        m_poc = PREREQ_OR_COREQ_RE.search(body)
        if m_poc:
            coreq_raw = m_poc.group(1).strip()
            p_exprs, w = parse_req_clause(coreq_raw)
            coreqs.extend(p_exprs)
            warnings.extend(f"{code} (p.{cat_page}): {msg}" for msg in w)
        else:
            m_pre = PREREQ_RE.search(body)
            if m_pre:
                prereq_raw = m_pre.group(1).strip()
                p_exprs, w = parse_req_clause(prereq_raw)
                prereqs.extend(p_exprs)
                warnings.extend(f"{code} (p.{cat_page}): {msg}" for msg in w)
            m_co = COREQ_RE.search(body)
            if m_co:
                coreq_raw = m_co.group(1).strip()
                c_exprs, w = parse_req_clause(coreq_raw)
                coreqs.extend(c_exprs)
                warnings.extend(f"{code} (p.{cat_page}): {msg}" for msg in w)

        # Clean description (strip trailing credits/prereq sentences for readability)
        desc = body
        if len(desc) > 420:
            desc = desc[:417].rsplit(" ", 1)[0] + "..."

        dept = code.split()[0]
        courses[code] = {
            "title": title,
            "short_title": make_short_title(title),
            "credits": int(credits) if credits.is_integer() else credits,
            "department": dept,
            "offering": normalize_offering(offering),
            "prereqs": prereqs,
            "coreqs": coreqs,
            "prereq_raw": prereq_raw,
            "coreq_raw": coreq_raw,
            "description": desc,
            "catalog_page": cat_page,
        }

    return courses, warnings


def main() -> None:
    if not PDF_PATH.exists():
        raise FileNotFoundError(f"Missing catalog PDF at {PDF_PATH}")
    courses, warnings = extract_courses_from_pdf(PDF_PATH)
    overrides_path = Path("data/overrides.yaml")
    if overrides_path.exists():
        overrides = yaml.safe_load(overrides_path.read_text(encoding="utf-8")) or {}
        for code, ov in overrides.items():
            if code in courses and isinstance(ov, dict):
                merged = dict(courses[code])
                merged.update(ov)
                courses[code] = merged
            else:
                courses[code] = ov
        print(f"Applied {len(overrides)} overrides from {overrides_path}")
    OUT_COURSES.parent.mkdir(parents=True, exist_ok=True)
    OUT_COURSES.write_text(
        yaml.safe_dump(courses, sort_keys=True, allow_unicode=True, width=100),
        encoding="utf-8",
    )
    warn_lines = [
        "# Catalog Extraction Warnings",
        "",
        f"Extracted **{len(courses)}** courses from `{PDF_PATH.name}` (pp. {DESC_START_PDF_PAGE - 10}–{DESC_END_PDF_PAGE - 10}).",
        f"Found **{len(warnings)}** warnings for manual review:",
        "",
    ] + [f"- {w}" for w in warnings]
    OUT_WARNINGS.write_text("\n".join(warn_lines) + "\n", encoding="utf-8")
    print(f"Extracted {len(courses)} courses -> {OUT_COURSES}")
    print(f"Recorded {len(warnings)} warnings -> {OUT_WARNINGS}")


if __name__ == "__main__":
    main()
