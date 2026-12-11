"""Calculate event operation costs from prices supplied by the project team."""
from __future__ import annotations
import argparse
import json
import math
from pathlib import Path

def estimate(attendees: int, scans: int, requests_per_scan: int, dashboard_polls: int, overrides: int) -> dict[str, int]:
    roster_pages = math.ceil(attendees / 500) if attendees else 0
    api_requests = attendees + scans * requests_per_scan + roster_pages + dashboard_polls * 2 + overrides
    notifier_records = scans + overrides
    return {
        "api_gateway_requests": api_requests,
        "lambda_invocations": api_requests + math.ceil(notifier_records / 10),
        "dynamodb_read_operations": scans * 2 + roster_pages + dashboard_polls * 2,
        "dynamodb_write_operations": attendees * 4 + scans * 5 + overrides * 3,
        "dynamodb_stored_items": attendees * 2 + scans * 2 + overrides * 2 + 2,
        "dynamodb_stream_records": notifier_records,
        "kms_generate_mac": attendees,
        "kms_verify_mac": scans * requests_per_scan,
        "kms_hmac_key_month": 1,
        "s3_get_requests": attendees * 4,
        "cloudfront_viewer_requests": api_requests + attendees * 4,
        "ses_emails": scans,
        "sns_publications": scans,
        "sqs_dlq_records": 0,
        "cloudwatch_events": api_requests + notifier_records,
        "cloudtrail_kms_events": attendees + scans * requests_per_scan,
        "waf_month": 0,
    }

PRICE_KEYS = {
    "api_gateway_requests": "api_gateway_request", "lambda_invocations": "lambda_invocation",
    "dynamodb_read_operations": "dynamodb_read_operation", "dynamodb_write_operations": "dynamodb_write_operation",
    "dynamodb_stored_items": "dynamodb_stored_item_month", "dynamodb_stream_records": "dynamodb_stream_record",
    "kms_generate_mac": "kms_generate_mac", "kms_verify_mac": "kms_verify_mac", "kms_hmac_key_month": "kms_hmac_key_month",
    "s3_get_requests": "s3_get_request", "cloudfront_viewer_requests": "cloudfront_viewer_request",
    "ses_emails": "ses_email", "sns_publications": "sns_publish", "sqs_dlq_records": "sqs_dlq_record",
    "cloudwatch_events": "cloudwatch_event", "cloudtrail_kms_events": "cloudtrail_kms_event", "waf_month": "waf_month",
}

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prices", type=Path, required=True, help="Team-maintained JSON unit prices")
    parser.add_argument("--attendees", type=int, default=500)
    parser.add_argument("--scans", type=int, default=600)
    parser.add_argument("--requests-per-scan", type=int, default=1)
    parser.add_argument("--dashboard-polls", type=int, default=180)
    parser.add_argument("--overrides", type=int, default=5)
    args = parser.parse_args()
    prices = json.loads(args.prices.read_text(encoding="utf-8"))
    counts = estimate(args.attendees, args.scans, args.requests_per_scan, args.dashboard_polls, args.overrides)
    total = 0.0; complete = True
    print("operation,count,unit_price,subtotal")
    for operation, count in counts.items():
        key = PRICE_KEYS[operation]; price = prices.get(key)
        if isinstance(price, (int, float)) and price >= 0:
            subtotal = count * price; total += subtotal
            print(f"{operation},{count},{price},{subtotal:.8f}")
        else:
            complete = False
            print(f"{operation},{count},,")
    if complete: print(f"TOTAL,,,{total:.8f}")
    else: print("TOTAL,,,incomplete: fill every unit price in the supplied JSON")

if __name__ == "__main__":
    main()
