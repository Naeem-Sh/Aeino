"""Legal-text bootstrap helpers.

The shipped v1 texts live under ``templates/`` and are rendered into the first
``agreement_documents`` row for each document_key at migrate time (ADR 0026).
From then on the table is the only source: every later version is authored or
uploaded in the admin Agreements page, and exactly one row per key is
``published`` (= active). Hosts accept the active version at registration; the
row id + sha256 are snapshot onto the ceremony so we can prove later which text
they accepted, even after a newer version is published.
"""

from pathlib import Path

_TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"


def read_legal_text(version: str) -> str:
    """Load a legal-terms version from disk. Raises if the file is missing."""
    path = _TEMPLATES_DIR / f"{version}.md"
    if not path.exists():
        raise FileNotFoundError(f"legal text {version} not found at {path}")
    return path.read_text(encoding="utf-8")
