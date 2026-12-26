"""Invitation module — the host's guest list for a published ceremony.

Phase 1 (this module today) owns *collecting* recipients: a host builds the
list by typing a name and phone, importing a spreadsheet, or picking from the
device contact list. All three land on the same bulk endpoint, so the server
has one contract to validate and one place to enforce the per-ceremony cap.

Phase 2 will own *sending* — which is why `InvitationRecipient` already carries
`status` / `invited_at`: a recipient row is the unit a dispatch will act on.
"""
