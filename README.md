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
python -m pip install -r requirements-dev.txt
python -m pytest -q
scripts\demo.ps1
```

On macOS or Linux, create the environment with `python3 -m venv .venv`, install the same requirements, run `python -m pytest -q`, and start the demo with `bash scripts/demo.sh`.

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

## Limits

- Offline mode queues provisional scans and syncs them later.
- Phone camera access needs HTTPS; phone camera use has not been tested.
- KMS HMAC verification needs one `VerifyMac` call per signed QR scan in AWS.
- Production cost has not been checked in the AWS Pricing Calculator.

Planned with Claude; code written with OpenAI Codex under the team's direction.
