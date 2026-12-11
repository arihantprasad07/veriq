"""Create Scanner and Organizer Cognito demo users with explicit approval."""
from __future__ import annotations
import argparse
import boto3

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stack-name", required=True)
    parser.add_argument("--region", required=True)
    parser.add_argument("--domain", default="example.com")
    parser.add_argument("--password", required=True, help="Temporary password, replaced immediately with a permanent one")
    parser.add_argument("--yes", action="store_true")
    args = parser.parse_args()
    if not args.yes:
        parser.error("Refusing AWS reads or writes without --yes")
    cfn = boto3.client("cloudformation", region_name=args.region)
    outputs = cfn.describe_stacks(StackName=args.stack_name)["Stacks"][0]["Outputs"]
    pool_id = next(row["OutputValue"] for row in outputs if row["OutputKey"] == "UserPoolId")
    cognito = boto3.client("cognito-idp", region_name=args.region)
    people = [("scanner1", "Scanner"), ("scanner2", "Scanner"), ("organizer1", "Organizer")]
    for username, group in people:
        cognito.admin_create_user(UserPoolId=pool_id, Username=f"{username}@{args.domain}", TemporaryPassword=args.password, MessageAction="SUPPRESS", UserAttributes=[{"Name": "email", "Value": f"{username}@{args.domain}"}, {"Name": "email_verified", "Value": "true"}])
        cognito.admin_set_user_password(UserPoolId=pool_id, Username=f"{username}@{args.domain}", Password=args.password, Permanent=True)
        cognito.admin_add_user_to_group(UserPoolId=pool_id, Username=f"{username}@{args.domain}", GroupName=group)
    print("Created two Scanner users and one Organizer user.")

if __name__ == "__main__":
    main()
