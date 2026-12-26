"""Accounting — slim CoA + double-entry journal, adapted from cc_fullstack.

Scope (MVP):
  - acc_account: hierarchical Chart of Accounts (Asset/Liability/Equity/Revenue/Expense)
  - acc_journal_entry: DRAFT → POSTED double-entry document
  - acc_journal_line: debit/credit lines that must balance

  - acc_fiscal_period: lockable accounting period + year-end close (ACC-5 / G-36)

Out of scope for now: currencies (everything is IRR), cost centers,
auto-journal templates. Add later if/when needed.
"""
