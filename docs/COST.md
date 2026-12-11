# Cost model inputs

These are operation counts for a sample event, not a bill estimate. Fill unit prices from the AWS Pricing Calculator in `docs/cost-prices.example.json`, copy it to a private working file, and run:

```sh
python scripts/cost_model.py --prices docs/cost-prices.example.json
```

Default assumptions: 500 attendees; 600 QR scans, all treated as signed QR checks; one check-in API request per scan; 180 organizer dashboard polls; five overrides; roster pages of at most 500 entries; every scan is treated as a successful check-in for the write estimate; and no retries, DLQ records, or failed scans. Dashboard poll means one stats request and one audit request. Operation counts do not account for DynamoDB item sizes, Lambda duration, data transfer, CloudFront cache hits, log volume, or the exact stream batching behavior; enter prices and refine quantities for the actual event.

| Service | Billable unit counted | Sample count per event | Unit price (fill from AWS Pricing Calculator) |
| --- | --- | ---: | --- |
| API Gateway HTTP API | API requests | 1,466 | |
| Lambda | Function invocations, including estimated notifier batches | 1,527 | |
| DynamoDB | Read operations (2 per scan, roster pages, stats and audit polls) | 1,561 | |
| DynamoDB | Write operations (sequence allocation, registration transaction, check-in transaction, overrides) | 5,015 | |
| DynamoDB | Approximate stored table items (profiles, registration indexes, requests, audit, counters) | 2,212 | |
| DynamoDB Streams | Audit records emitted by scans and overrides | 605 | |
| KMS | `GenerateMac` calls (one per registration) | 500 | |
| KMS | `VerifyMac` calls (one per signed QR scan) | 600 | |
| KMS | HMAC key monthly fee | 1 key-month | |
| S3 | Static-site object requests (four files per attendee visit assumption) | 2,000 | |
| CloudFront | Static and API viewer requests | 3,466 | |
| SES | Success notification emails (all scans assumed successful) | 600 | |
| SNS | Success notification publications | 600 | |
| SQS DLQ | Failed notification records | 0 | |
| CloudWatch | API/Lambda logs and custom metric observations | Event dependent | |
| CloudTrail | KMS API management events | 1,100 | |
| AWS WAF | Optional WebACL monthly fee (disabled by default) | 0 | |

The one-call-per-scan KMS count is intentionally explicit: token verification invokes `VerifyMac`; manual registration-ID checks do not. The optional CloudFront WAF has a fixed monthly fee and is disabled by default. This table contains no unit prices or estimated dollar totals.
