"""Publish the static web client using outputs from an existing SAM stack."""
from __future__ import annotations
import argparse
import json
import mimetypes
from pathlib import Path
import boto3
from local.handlers import ROOT

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stack-name", required=True)
    parser.add_argument("--region", required=True)
    parser.add_argument("--yes", action="store_true")
    args = parser.parse_args()
    if not args.yes:
        parser.error("Refusing AWS reads or writes without --yes")
    outputs = boto3.client("cloudformation", region_name=args.region).describe_stacks(StackName=args.stack_name)["Stacks"][0]["Outputs"]
    values = {row["OutputKey"]: row["OutputValue"] for row in outputs}
    runtime = {"mode": "cognito", "region": args.region, "clientId": values["UserPoolClientId"], "apiBase": values["CloudFrontUrl"]}
    (ROOT / "web" / "config.js").write_text(f"export const config = Object.freeze(JSON.parse('{json.dumps(runtime, separators=(',', ':'))}'));\n", encoding="utf-8")
    s3 = boto3.client("s3", region_name=args.region)
    for path in (ROOT / "web").rglob("*"):
        if path.is_file():
            content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            s3.upload_file(str(path), values["BucketName"], path.relative_to(ROOT / "web").as_posix(), ExtraArgs={"ContentType": content_type})
    boto3.client("cloudfront", region_name=args.region).create_invalidation(DistributionId=values["CloudFrontUrl"].split("//", 1)[-1].split(".", 1)[0], InvalidationBatch={"Paths": {"Quantity": 1, "Items": ["/*"]}, "CallerReference": str(__import__("time").time_ns())})
    print("Web files uploaded and CloudFront invalidation requested.")

if __name__ == "__main__":
    main()
