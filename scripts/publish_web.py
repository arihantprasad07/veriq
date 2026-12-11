
from __future__ import annotations
import argparse
import json
import mimetypes
from pathlib import Path
import shutil
import tempfile
import time
import boto3
from local.handlers import ROOT

def main() -> None:
    parser = argparse.ArgumentParser(description="Publish the web app")
    parser.add_argument("--stack-name", required=True)
    parser.add_argument("--region", required=True)
    parser.add_argument("--yes", action="store_true")
    args = parser.parse_args()
    if not args.yes:
        parser.error("Refusing AWS reads or writes without --yes")
    outputs = boto3.client("cloudformation", region_name=args.region).describe_stacks(StackName=args.stack_name)["Stacks"][0]["Outputs"]
    values = {row["OutputKey"]: row["OutputValue"] for row in outputs}
    runtime = {"mode": "cognito", "region": args.region, "clientId": values["UserPoolClientId"], "apiBase": values["CloudFrontUrl"]}
    with tempfile.TemporaryDirectory(prefix="veriq-web-") as folder:
        site = Path(folder) / "web"
        shutil.copytree(ROOT / "web", site)
        (site / "config.js").write_text(f"export const config = Object.freeze(JSON.parse('{json.dumps(runtime, separators=(',', ':'))}'));\n", encoding="utf-8")
        s3 = boto3.client("s3", region_name=args.region)
        for path in site.rglob("*"):
            if path.is_file():
                content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
                s3.upload_file(str(path), values["BucketName"], path.relative_to(site).as_posix(), ExtraArgs={"ContentType": content_type})
    boto3.client("cloudfront", region_name=args.region).create_invalidation(DistributionId=values["DistributionId"], InvalidationBatch={"Paths": {"Quantity": 1, "Items": ["/*"]}, "CallerReference": str(time.time_ns())})
    print("Web files uploaded and CloudFront invalidation requested.")

if __name__ == "__main__":
    main()
