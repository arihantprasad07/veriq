from __future__ import annotations
import argparse
import getpass
import boto3

def main() -> None:
    parser = argparse.ArgumentParser(description="Create staff users")
    parser.add_argument("--stack-name", required=True)
    parser.add_argument("--region", required=True)
    parser.add_argument("--domain", default="example.com")
    parser.add_argument("--password")
    parser.add_argument("--yes", action="store_true")
    args = parser.parse_args()
    if not args.yes:
        parser.error("Refusing AWS reads or writes without --yes")
    password = args.password or getpass.getpass("Password for these users: ")
    if not password:
        parser.error("A password is required")
    cfn = boto3.client("cloudformation", region_name=args.region)
    outputs = cfn.describe_stacks(StackName=args.stack_name)["Stacks"][0]["Outputs"]
    pool_id = next(row["OutputValue"] for row in outputs if row["OutputKey"] == "UserPoolId")
    cognito = boto3.client("cognito-idp", region_name=args.region)
    people = [("scanner1", "Scanner"), ("scanner2", "Scanner"), ("organizer1", "Organizer")]
    for username, group in people:
        cognito.admin_create_user(UserPoolId=pool_id, Username=f"{username}@{args.domain}", TemporaryPassword=password, MessageAction="SUPPRESS", UserAttributes=[{"Name": "email", "Value": f"{username}@{args.domain}"}, {"Name": "email_verified", "Value": "true"}])
        cognito.admin_set_user_password(UserPoolId=pool_id, Username=f"{username}@{args.domain}", Password=password, Permanent=True)
        cognito.admin_add_user_to_group(UserPoolId=pool_id, Username=f"{username}@{args.domain}", GroupName=group)
    print("Usernames: scanner1, scanner2, organizer1")

if __name__ == "__main__":
    main()
