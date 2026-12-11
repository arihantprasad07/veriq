# VerIQ implementation claims

| Claim | Where proven | Status |
| --- | --- | --- |
| Signed QR with registration-ID fallback | `common/signer.py`, `functions/checkin/app.py`, tests | done |
| Forged QR rejected before any attendee data is read | `functions/checkin/app.py`, tests (request-replay record is read first) | done |
| Atomic check-in | `common/repo.py`, deterministic stale-read test under moto; real DynamoDB: `scripts/concurrency_check.py` after deployment | done: conditional write proven by the deterministic stale-read test under moto; thread race is opt-in; real-DynamoDB check pending |
| Paginated roster for scanner cache | `functions/roster/app.py`, pagination and local HTTP tests | done |
| Provisional offline scan queue and sync | `web/app.js`; phone/camera and browser storage behavior not exercised in automated tests | pending device verification |
| Local demo adapter and fake login | `local/server.py`, local HTTP integration tests | done |
| Safe retries on transaction conflict | `common/repo.py`, injected-conflict tests | done |
| Retry-safe scans via request ID | `common/repo.py`, tests | done |
| Scanner/Organizer roles | `common/auth.py`, handlers, tests | done |
| Duplicate or shared QR flagged, name shown, organizer override logged in audit | check-in/override handlers, tests | done |
| Live count | stats handler, tests | done |
| Failed notification never blocks entry (DLQ) | notifier handler; infrastructure pending | pending |
| Alarm on odd scan patterns (BadScans metric) | `common/metrics.py`, tests; alarm pending | pending |
| Audit trail | `common/repo.py`, handlers, tests | done |
| DynamoDB point-in-time recovery | SAM stage | pending |
| WAF/throttling | SAM stage | pending |
| Phone camera scanning | `web/app.js` uses BarcodeDetector with bundled jsQR fallback; phone camera behavior not yet exercised | pending device verification |
| SAM stack validation and deployment | `template.yaml`; basic `sam validate` passed, cfn-lint blocked by Windows application control; not deployed | pending lint and account deployment |
