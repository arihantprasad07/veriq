# Implementation claims

| Claim | Where proven | Status |
| --- | --- | --- |
| Signed QR with registration-ID fallback | `common/signer.py`, `functions/checkin/app.py`, tests | done |
| Forged QR rejected before any database read | `functions/checkin/app.py`, tests | done |
| Atomic check-in (simultaneous scans: one wins) | `common/repo.py`, tests | done |
| Retry-safe scans via request ID | `common/repo.py`, tests | done |
| Scanner/Organizer roles | `common/auth.py`, handlers, tests | done |
| Duplicate or shared QR flagged, name shown, organizer override logged in audit | check-in/override handlers, tests | done |
| Live count | stats handler, tests | done |
| Failed notification never blocks entry (DLQ) | notifier handler; infrastructure pending | pending |
| Alarm on odd scan patterns (BadScans metric) | `common/metrics.py`, tests; alarm pending | pending |
| Audit trail | `common/repo.py`, handlers, tests | done |
| DynamoDB point-in-time recovery | SAM stage | pending |
| WAF/throttling | SAM stage | pending |
| Phone camera scanning | frontend stage | pending |
