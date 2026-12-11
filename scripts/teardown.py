from __future__ import annotations
import argparse
import boto3

def empty_bucket(s3, bucket: str) -> None:
    versioning = s3.get_bucket_versioning(Bucket=bucket).get("Status")
    if versioning in {"Enabled", "Suspended"}:
        markers = {}
        while True:
            page = s3.list_object_versions(Bucket=bucket, **markers)
            objects = [
                {"Key": row["Key"], "VersionId": row["VersionId"]}
                for row in page.get("Versions", []) + page.get("DeleteMarkers", [])
            ]
            for offset in range(0, len(objects), 1000):
                s3.delete_objects(Bucket=bucket, Delete={"Objects": objects[offset:offset + 1000], "Quiet": True})
            if not page.get("IsTruncated"):
                return
            markers = {"KeyMarker": page["NextKeyMarker"]}
            if page.get("NextVersionIdMarker"):
                markers["VersionIdMarker"] = page["NextVersionIdMarker"]
    else:
        marker = {}
        while True:
            page = s3.list_objects_v2(Bucket=bucket, **marker)
            objects = [{"Key": row["Key"]} for row in page.get("Contents", [])]
            if objects:
                s3.delete_objects(Bucket=bucket, Delete={"Objects": objects, "Quiet": True})
            if not page.get("IsTruncated"):
                return
            marker = {"ContinuationToken": page["NextContinuationToken"]}

def main() -> None:
    parser = argparse.ArgumentParser(description="Delete the demo stack")
    parser.add_argument("--stack-name", required=True)
    parser.add_argument("--region", required=True)
    parser.add_argument("--yes", action="store_true")
    args = parser.parse_args()
    if not args.yes:
        parser.error("Refusing AWS reads or writes without --yes")
    cfn = boto3.client("cloudformation", region_name=args.region)
    outputs = cfn.describe_stacks(StackName=args.stack_name)["Stacks"][0]["Outputs"]
    values = {row["OutputKey"]: row["OutputValue"] for row in outputs}
    s3 = boto3.client("s3", region_name=args.region)
    empty_bucket(s3, values["BucketName"])
    cfn.delete_stack(StackName=args.stack_name)
    cfn.get_waiter("stack_delete_complete").wait(StackName=args.stack_name)
    kms = boto3.client("kms", region_name=args.region)
    key = kms.describe_key(KeyId=values["KeyId"])["KeyMetadata"]
    if key["KeyState"] != "PendingDeletion":
        kms.schedule_key_deletion(KeyId=values["KeyId"], PendingWindowInDays=7)
    print("Stack deleted; KMS key deletion is scheduled.")

if __name__ == "__main__":
    main()
