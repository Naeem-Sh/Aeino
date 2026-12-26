"""The ceremony's display name — derived, never stored, never host-authored.

A ceremony used to carry a free-text ``title``. Hosts left it blank far more
often than not, so the backend auto-filled it as ``{type} {primary} و
{secondary}`` — which meant the stored string duplicated data that already lived
in structured columns, and drifted from them on every later edit. Worse, a host
who *did* type their own wording could name a wedding «نامزدی» or a ترحیم «یادبود»,
and that free text was then presented to guests as the ceremony's identity.

So the column is gone and the name is computed from the two facts that actually
identify a ceremony: its type, and its principal characters. Every surface that
needs a name — SMS, receipts, the host's list, admin search, the payment
gateway's description — reads it from here, so they can never disagree.

Two forms of the same rule:

* :func:`ceremony_display_name` for values already in Python.
* :func:`ceremony_display_name_expr` for SQL, so a query can select the name as
  one column and its consumers stay unchanged. Requires ``CeremonyType`` to be
  joined into the statement.
"""

from sqlalchemy import ColumnElement, func

from .models import Ceremony, CeremonyType


def ceremony_display_name(
    type_name_fa: str,
    beneficiary_primary_name: str | None,
    beneficiary_secondary_name: str | None,
) -> str:
    """``«{type} {primary} و {secondary}»`` — omitting whatever is missing.

    Falls back to the bare type name when no principal character is recorded
    (a type may configure no roles at all), and never returns an empty string.
    """
    names = [
        (beneficiary_primary_name or "").strip(),
        (beneficiary_secondary_name or "").strip(),
    ]
    joined = " و ".join(part for part in names if part)
    return f"{type_name_fa.strip()} {joined}".strip() or type_name_fa.strip() or "مراسم"


def ceremony_display_name_expr() -> ColumnElement[str]:
    """The same name, composed in SQL.

    ``concat_ws`` drops NULL arguments, and ``nullif(trim(x), '')`` turns an
    empty-but-not-NULL name into one, so a missing beneficiary leaves no dangling
    separator. The statement must already join ``CeremonyType``.
    """
    names = func.concat_ws(
        " و ",
        func.nullif(func.trim(Ceremony.beneficiary_primary_name), ""),
        func.nullif(func.trim(Ceremony.beneficiary_secondary_name), ""),
    )
    composed = func.trim(
        func.concat_ws(" ", func.trim(CeremonyType.name_fa), func.nullif(names, ""))
    )
    # Outer-joined statements (a settlement with no ceremony) would otherwise get
    # an empty string where every consumer expects NULL.
    return func.nullif(composed, "")
