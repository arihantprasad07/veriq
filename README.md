# Event Check-In & Attendance Tracker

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
