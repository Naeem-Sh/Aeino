"""Admin pricing module — the one editor for every number a gift costs.

Owns the commission rule (mode + fixed + percent + min/max), the gift amount
bounds, and the refund auto-approval threshold. These lived in three places that
could disagree: the generic Settings table, the Formulas page, and a hardcoded
constant in the guest UI. See operations/gift/commission.py for the resolver
that reads what this module writes.
"""
