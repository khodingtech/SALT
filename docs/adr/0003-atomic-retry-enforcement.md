# 0003 Enforce attempts during claim

Polling can lose a race to another claim. BEGIN IMMEDIATE serializes selection
of eligible rows below the ceiling and their token and attempt updates. No new
columns are needed. An active final lease remains valid until expiration.
Attempts persist across runs. All writers must use the same policy because the
ceiling is supplied by the caller. Mixed-version writers are unsupported.
