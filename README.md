# Lander College for Men — Degree Flowcharts & Interactive Dashboard

Queens College-style printable degree flowchart/dependency graphs (vector SVG & US Letter PDF) and an interactive static web dashboard for **Lander College for Men (LCM)** majors, honors tracks, and minors.

Data is sourced from the **2025–2026 Lander Colleges Catalog** (`sources/Lander_College_Catalog.pdf`) and supplemented where needed with official `lcm.touro.edu/academics/` pages.

## Quick Start

This project uses [`uv`](https://docs.astral.sh/uv/) for environment and dependency management.

```powershell
# Install Python dependencies
uv sync

# One-time Chromium download for PDF export
uv run playwright install chromium

# Validate all courses & program YAML files
uv run python scripts/validate_data.py

# Generate SVG + US Letter PDFs for all LCM programs + combined booklet
uv run python scripts/generate_flowcharts.py --all --format svg,pdf --booklet

# Generate a single program
uv run python scripts/generate_flowcharts.py --program cs-bs --format svg,pdf

# Build and serve the interactive dashboard
uv run python scripts/build_dashboard.py
uv run python -m http.server -d dashboard 8000
```

Then open `http://localhost:8000` in your browser.

## Editing Programs & Courses

- **Master courses**: `data/courses.yaml` — edit course titles, credits, offering terms, `prereqs`, or `coreqs`.
- **Programs**: `data/programs/*.yaml` — one easily configurable YAML file per major, honors track, or minor. You can tweak `external_prereqs`, `required` (including `any_of` choice boxes), `electives`, `footnotes`, or optional `layout.tiers` overrides.
- **Re-run validation & generation**: `uv run python scripts/validate_data.py` followed by `uv run python scripts/generate_flowcharts.py --all --booklet` and `uv run python scripts/build_dashboard.py`.

## Outputs

- `output/svg/<program-id>.svg` — Vector SVG flowcharts
- `output/pdf/<program-id>.pdf` — Print-ready single-page US Letter vector PDFs
- `output/pdf/lcm_all_flowcharts.pdf` — Combined PDF booklet of all LCM programs
- `dashboard/` — Self-contained static web dashboard (deployable to GitHub Pages)
