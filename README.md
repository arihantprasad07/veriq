# VerIQ — Event Check-In & Attendance Tracker

A serverless attendance tracker for a cloud hackathon. Attendees receive a signed QR pass; Scanner volunteers scan it or enter a registration ID, while Organizers can review live counts and audit events.

## Architecture

| Component | Responsibility |
| --- | --- |
| API Gateway + Lambda | HTTP API routes invoke small Python handlers. |
| Cognito groups + JWT authorizer | Scanner and Organizer route permissions. |
| DynamoDB TransactWriteItems | Conditional check-in, request replay protection, counters and audit records. |
| KMS HMAC | Signs and verifies QR payloads; the key remains in KMS. |
| Streams -> Lambda -> SES/SNS + SQS DLQ | Sends success notifications asynchronously; failed records are retried and sent to a dead-letter queue. |
| CloudWatch alarms | Observe BadScans, Lambda errors, and DLQ depth. |
| CloudFront + private S3 | Serves the static web client; `/api/*` is forwarded to the HTTP API without caching. |

## Quick start

Use Python 3.12 for the Lambda build. Create and activate a virtual environment, install development dependencies, and run the tests:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
pytest -q
```

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
pytest -q
```

## Local demo

The demo uses moto's in-memory DynamoDB-compatible store and local-only fake sign-in. Once the development packages are installed, the demo itself works without internet access.

```powershell
python -m local.server --port 8000 --seed 25
```

Open `http://127.0.0.1:8000`. For a phone on the same network, run `python -m local.server --host 0.0.0.0 --port 8000 --https`; the generated certificate is self-signed and may require a browser trust step. Demo usernames/passwords are in `local/demo_users.json` and are for local demo use only. See [docs/DEMO.md](docs/DEMO.md) and [docs/OFFLINE.md](docs/OFFLINE.md).

## AWS deployment

**Billing warning:** KMS keys have a fixed monthly fee; optional WAF also has a fixed monthly fee. Deploy only in the team's own account, set an AWS Budget alert first, and run teardown afterwards.

The planner prints the commands without running them:

```powershell
python scripts/deploy.py --stack-name veriq-demo --region us-east-1
```

The script runs `sam build` and `sam deploy` only when explicitly given `--yes`. Publish the web app, create Cognito users, and tear down only through their respective scripts with `--yes`. The optional WAF template is `infra/waf-us-east-1.yaml`; it must be deployed in us-east-1 and is off by default.

## Layout

```text
local/                    moto-backed local HTTP server and fake demo users
src/layer/python/common/  Shared config, signing, data, auth, HTTP and metrics
src/functions/            Lambda route handlers
web/                      Static mobile-first frontend
tests/                    Unit, moto, local HTTP and static frontend tests
template.yaml             SAM application stack
docs/                     Architecture, offline, demo, cost, QA and claims
```

## Status

1. Complete — repository scaffold and backend
2. Complete — SAM infrastructure template
3. Complete — frontend and provisional offline queue
4. Complete — local demo and integration tests
5. Deploy and verify in our own AWS account (**not done**)

## Known limitations

- Registration sequence IDs can have gaps after a failed registration; the registered count increments atomically only when attendee records are created.
- Passes expire after 30 days by default; `QR_TTL_HOURS` is set per event.
- The single `STATS/TOTAL` counter item can conflict under heavy load. The backend retries transaction conflicts; sharding is the next step for very large events.
- The single `GSI1PK` value `AUDIT` can become a hot key at very large scale; it is suitable for thousands of scans.
- KMS HMAC verification requires one KMS call per signed QR scan. Offline entries are provisional until the server verifies them.
- Camera decoding uses `BarcodeDetector` when available. A jsQR bundle is not included because npm was unavailable; manual ID and token entry remain available.

## What the tests prove

The deterministic stale-read test under moto verifies the conditional write permits only one of two already-read attendee records to check in. The simultaneous-thread race is opt-in because moto is not thread-safe; real DynamoDB concurrency is pending a run of `scripts/concurrency_check.py` against a deployed stack. Local HTTP tests cover the API adapter, auth, roster, check-in, override and notification failure isolation. They do not verify camera behavior on a phone or behavior on real AWS. The SAM template passes basic `sam validate`; `sam validate --lint` and cfn-lint were blocked by Windows application control blocking cfn-lint's native regex extension.
