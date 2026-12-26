"""Safe formula engine — AST whitelist evaluator.

Design (ADR 0015):
  1. ast.parse(formula, mode='eval')
  2. SafeFormulaValidator visits the tree — every node must be in the whitelist
  3. compile() + eval() with restricted_globals = {'__builtins__': {}}
     and only the SAFE_FUNCTIONS + the caller-supplied variables.

Never accepts:
  - Attribute access (x.y) — prevents method lookup on built-ins
  - Subscript (x[y]) — prevents dict/list lookups that could leak
  - Lambdas, defs, comprehensions, imports
  - Any Pow with constant exponent > 10 (prevents 2**1_000_000 DoS)
"""

import ast
from collections.abc import Iterable
from typing import Any

from errors import ErrorCode

# Built-in functions that may be called from a formula
SAFE_FUNCTIONS: dict[str, Any] = {
    "min": min,
    "max": max,
    "abs": abs,
    "round": round,
    "int": int,
    "float": float,
    "len": len,
    "bool": bool,
}

# AST node types that may appear in a formula tree
_ALLOWED_NODES: tuple[type, ...] = (
    ast.Expression,
    ast.Constant,
    ast.Name,
    ast.Load,
    ast.Tuple,
    # arithmetic
    ast.BinOp,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.FloorDiv,
    ast.Mod,
    ast.Pow,
    # unary
    ast.UnaryOp,
    ast.USub,
    ast.UAdd,
    ast.Not,
    # compare / bool
    ast.Compare,
    ast.Eq,
    ast.NotEq,
    ast.Lt,
    ast.LtE,
    ast.Gt,
    ast.GtE,
    ast.In,
    ast.NotIn,
    ast.BoolOp,
    ast.And,
    ast.Or,
    # conditional
    ast.IfExp,
    # function call (validated separately — name must be in SAFE_FUNCTIONS)
    ast.Call,
)


class FormulaError(Exception):
    """Base for formula errors with a structured ErrorCode."""

    def __init__(self, code: ErrorCode, message: str = ""):
        super().__init__(message or code.value)
        self.code = code


class SafeFormulaValidator(ast.NodeVisitor):
    """Walk the AST and reject anything outside the whitelist."""

    def __init__(self, allowed_names: Iterable[str]):
        self._allowed_names = set(allowed_names)

    def visit(self, node: ast.AST) -> None:
        if not isinstance(node, _ALLOWED_NODES):
            raise FormulaError(
                ErrorCode.FORMULA_FORBIDDEN_NODE,
                f"node {type(node).__name__} not allowed",
            )
        super().visit(node)

    def visit_Name(self, node: ast.Name) -> None:
        if node.id in SAFE_FUNCTIONS:
            return
        if node.id not in self._allowed_names:
            raise FormulaError(
                ErrorCode.FORMULA_UNKNOWN_VARIABLE,
                f"unknown variable: {node.id}",
            )

    def visit_Call(self, node: ast.Call) -> None:
        # Only direct Name(...) calls allowed — no x.y(...) or x[i](...)
        if not isinstance(node.func, ast.Name) or node.func.id not in SAFE_FUNCTIONS:
            raise FormulaError(
                ErrorCode.FORMULA_UNKNOWN_FUNCTION,
                f"unknown function: {ast.unparse(node.func)}",
            )
        # No keyword arguments
        if node.keywords:
            raise FormulaError(
                ErrorCode.FORMULA_FORBIDDEN_NODE,
                "keyword arguments not allowed in formula calls",
            )
        for arg in node.args:
            self.visit(arg)

    def visit_BinOp(self, node: ast.BinOp) -> None:
        # Guard against DoS via huge Pow exponents
        if isinstance(node.op, ast.Pow):
            if isinstance(node.right, ast.Constant) and isinstance(node.right.value, int | float):
                if abs(float(node.right.value)) > 10:
                    raise FormulaError(
                        ErrorCode.FORMULA_FORBIDDEN_NODE,
                        "exponent too large (max 10)",
                    )
            else:
                raise FormulaError(
                    ErrorCode.FORMULA_FORBIDDEN_NODE,
                    "exponent must be a constant",
                )
        self.visit(node.left)
        self.visit(node.right)


def validate_formula(expression: str, allowed_names: Iterable[str]) -> ast.Expression:
    """Parse and validate. Returns the compiled AST. Raises FormulaError on issues."""
    if not expression or not expression.strip():
        raise FormulaError(ErrorCode.FORMULA_SYNTAX_ERROR, "empty formula")
    if len(expression) > 4000:
        raise FormulaError(ErrorCode.FORMULA_SYNTAX_ERROR, "formula too long")

    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise FormulaError(ErrorCode.FORMULA_SYNTAX_ERROR, str(exc)) from exc

    validator = SafeFormulaValidator(allowed_names)
    validator.visit(tree)
    return tree


_COMPILED_CACHE: dict[str, Any] = {}


def evaluate_formula(expression: str, variables: dict[str, Any]) -> Any:
    """Validate, compile (cached), and execute a formula with the given variables."""
    cache_key = expression.strip()
    if cache_key not in _COMPILED_CACHE:
        tree = validate_formula(cache_key, variables.keys())
        _COMPILED_CACHE[cache_key] = compile(tree, "<formula>", "eval")
        # Cap cache to avoid unbounded growth
        if len(_COMPILED_CACHE) > 256:
            # Drop oldest half (insertion order)
            for k in list(_COMPILED_CACHE.keys())[:128]:
                _COMPILED_CACHE.pop(k, None)

    compiled = _COMPILED_CACHE[cache_key]
    safe_globals: dict[str, Any] = {"__builtins__": {}, **SAFE_FUNCTIONS}
    try:
        return eval(compiled, safe_globals, dict(variables))  # noqa: S307 — sandboxed
    except FormulaError:
        raise
    except Exception as exc:
        raise FormulaError(ErrorCode.FORMULA_EVAL_ERROR, str(exc)) from exc


# Pre-defined formula contexts.
# Adding a new formula template? Add its context here.

COMMISSION_GIFT_CONTEXT: dict[str, type] = {
    "amount": int,
    "ceremony_type": str,
    "host_tier": str,
    "gift_count_today": int,
    "is_proxy_gift": bool,
}

SUGGESTED_GIFT_AMOUNT_CONTEXT: dict[str, type] = {
    "ceremony_type": str,
    "guest_count_estimate": int,
    "host_tier": str,
}

# ADR 0035 — what a host pays to send the guest invitations. `base_fee` and
# `packages_price` are already resolved from the settings and the catalogue when
# the expression runs, so the default expression is their sum; the other four
# are there so an operator can discount by volume or by ceremony type.
INVITATION_FEE_CONTEXT: dict[str, type] = {
    "base_fee": int,
    "packages_price": int,
    "credits": int,
    "recipient_count": int,
    "attempts": int,
    "ceremony_type": str,
}

ALL_CONTEXTS: dict[str, dict[str, type]] = {
    "commission.gift": COMMISSION_GIFT_CONTEXT,
    "gift.suggested_amount": SUGGESTED_GIFT_AMOUNT_CONTEXT,
    "invitation.fee": INVITATION_FEE_CONTEXT,
}


def context_keys(code: str) -> list[str]:
    return list(ALL_CONTEXTS.get(code, {}).keys())


def default_sample_for_context(code: str) -> dict[str, Any]:
    """Sane defaults used by the preview UI when the user does not supply values."""
    if code == "commission.gift":
        return {
            "amount": 500_000,
            "ceremony_type": "wedding",
            "host_tier": "silver",
            "gift_count_today": 12,
            "is_proxy_gift": False,
        }
    if code == "gift.suggested_amount":
        return {
            "ceremony_type": "wedding",
            "guest_count_estimate": 200,
            "host_tier": "silver",
        }
    if code == "invitation.fee":
        return {
            "base_fee": 100_000,
            "packages_price": 400_000,
            "credits": 100,
            "recipient_count": 80,
            "attempts": 2,
            "ceremony_type": "wedding",
        }
    return {}
