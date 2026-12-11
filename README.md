# VerIQ

VerIQ is an event check-in prototype that gives attendees QR passes and records scans. It has a local demo that runs with moto and does not need an AWS account, paid resources, or an internet connection after dependencies are installed.

## Design

| Component | Prototype | AWS service |
| --- | --- | --- |
| HTTP API and handlers | Threaded Python server and Lambda handlers | API Gateway and Lambda |
| Attendee records | moto DynamoDB table | DynamoDB |
| Pass signing | Local HMAC signer | AWS KMS HMAC |
| Staff sign-in | Local demo users | Cognito |
| Notifications | Local log and retry queue | DynamoDB Streams, SES, SNS, SQS |
| Web app | Local static files | Private S3 and CloudFront |

## Run

Create a virtual environment and install the development packages. Package installation needs internet access; after that, the local demo runs offline.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
scripts\demo.ps1
```

On macOS or Linux, use `python3 -m venv .venv`, `.venv/bin/python -m pip install -r requirements-dev.txt`, `.venv/bin/python -m pytest -q`, and `bash scripts/demo.sh`.

The demo server seeds 25 attendees, listens on `0.0.0.0:8000` over HTTPS, and prints the local network URLs and demo sign-ins. It uses a self-signed certificate.

## Demo

1. Start the server with `scripts\demo.ps1` or `bash scripts/demo.sh`.
2. Open a printed URL and sign in as Scanner: `scanner1` / `scanner1-demo`.
3. Register an attendee and scan the QR pass shown on screen.
4. Scan the same pass again; the duplicate is flagged.
5. Enter a changed token; the forged pass is rejected.
6. Sign in as Organizer: `organizer1` / `organizer1-demo`, then open Dashboard.
7. Override the duplicate and enter a reason.
8. Review the audit feed for the scan and override.

## Deploy

Use your team's AWS account. Set a monthly budget alert in AWS Budgets before deploying.

1. `sam validate --lint --template-file template.yaml --region us-east-1`
2. `python scripts/deploy.py --stack-name veriq-demo --region us-east-1 --yes`
3. `python scripts/make_users.py --stack-name veriq-demo --region us-east-1 --domain <team-domain> --yes`
4. `python scripts/publish_web.py --stack-name veriq-demo --region us-east-1 --yes`
5. Sign in to the deployed scanner, then run `python scripts/concurrency_check.py --base-url <api-url> --qr-token <fresh-token> --bearer-token <access-token>`.
6. After the event, run `python scripts/teardown.py --stack-name veriq-demo --region us-east-1 --yes`.

The KMS key has a monthly fee; schedule it for deletion after the event.

## Limits

- Offline mode queues provisional scans and syncs them later.
- Phone camera access needs HTTPS; phone camera use has not been tested.
- KMS HMAC verification needs one `VerifyMac` call per signed QR scan in AWS.
- Production cost has not been checked in the AWS Pricing Calculator.

Planned with Claude; code written with OpenAI Codex under the team's direction.
