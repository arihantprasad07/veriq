# VerIQ — Event Check-In & Attendance Tracker

A serverless attendance tracker for a cloud hackathon. Attendees receive a signed QR pass; Scanner volunteers scan it or enter a registration ID, while Organizers can review live counts and audit events.

## Architecture

| Component | Responsibility |
| --- | --- |
| API Gateway + Lambda | HTTP API routes invoke small Python handlers. |
| Cognito groups + JWT authorizer | Scanner and Organizer route permissions. |
| DynamoDB TransactWriteItems | Atomic check-in, request replay protection, counters and audit records. |
| KMS HMAC | Signs QR payloads; local HMAC is available for development and tests. |
| Streams -> Lambda -> SES/SNS + SQS DLQ | Sends success notifications asynchronously; failed delivery can be retried and sent to a dead-letter queue. |
| CloudWatch alarm on BadScans | Observes invalid, unknown and duplicate scan patterns. |

## Development

Use Python 3.11 or 3.12. Create and activate a virtual environment, then install development dependencies and run tests:

```sh
python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements-dev.txt
pytest -q
```

## Layout

```text
src/layer/python/common/   Shared configuration, signing, data, auth, HTTP and metrics
src/functions/             Lambda handlers
tests/                     Unit and integration tests
docs/                      Implementation claims
.github/workflows/         CI workflow
```

## Status

1. **In progress** — repository scaffold, backend and tests
2. Pending — SAM infrastructure
3. Pending — frontend
4. Pending — local server and integration
5. Pending — deployment and operational hardening

## Known limitations

- Registration IDs can have gaps if registration fails after sequence allocation; the registered count increments atomically only when the attendee and registration index are created.
- Passes expire after 30 days by default; `QR_TTL_HOURS` is set per event.
- The single `STATS/TOTAL` counter item can conflict under heavy load. The backend retries transaction conflicts; sharding is the next step for very large events.
- The single `GSI1PK` value `AUDIT` can become a hot key at very large scale; it is suitable for thousands of scans.
- KMS HMAC verification requires one KMS call per QR verification.
- Offline scanning is planned, not built.
- If two gates sync after scanning the same attendee offline, the first request to reach the server wins; the duplicate response returns the original check-in time and gate for an organizer to resolve.

## What the tests prove

The deterministic stale-read test under moto proves that DynamoDB's conditional write allows only one of two previously read attendee records to be checked in. Moto does not reliably model a simultaneous thread race, so that test is opt-in with `RUN_THREAD_RACE=1`. Real-DynamoDB concurrency is only proven by running `scripts/concurrency_check.py` against a deployed API; that check has not been run in this stage.
