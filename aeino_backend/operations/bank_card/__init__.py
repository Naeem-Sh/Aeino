"""Bank card module — host's IBAN/card for receiving gift settlements.

ADR 0020 introduced the BankCard entity to detach the receiving bank
account from the ceremony row (v0.1 stored `beneficiary_iban` directly on
the ceremony). A host can have multiple cards; one is marked `is_default`,
and each ceremony references the card chosen at registration time.
"""
