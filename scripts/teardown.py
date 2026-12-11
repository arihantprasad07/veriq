"""Empty the stack's static bucket and delete the stack with explicit approval."""
from __future__ import annotations
import argparse
import boto3

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stack-name", required=True)
    parser.add_argument("--region", required=True)
    parser.add_argument("--yes", action="store_true")
    args = parser.parse_args()
    if not args.yes:
        parser.error("Refusing AWS reads or writes without --yes")
    cfn = boto3.client("cloudformation", region_name=args.region)
    outputs = cfn.describe_stacks(StackName=args.stack_name)["Stacks"][0]["Outputs"]
    bucket = next(row["OutputValue"] for row in outputs if row["OutputKey"] == "BucketName")
    s3 = boto3.client("s3", region_name=args.region)
    while True:
        page = s3.list_objects_v2(Bucket=bucket)
        objects = [{"Key": row["Key"]} for row in page.get("Contents", [])]
        if not objects: break
        s3.delete_objects(Bucket=bucket, Delete={"Objects": objects, "Quiet": True})
        if not page.get("IsTruncated"): break
    cfn.delete_stack(StackName=args.stack_name)
    print("Stack deletion requested.")

if __name__ == "__main__":
    main()
