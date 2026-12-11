"""Print or explicitly run SAM build/deploy commands."""
from __future__ import annotations
import argparse
import shlex
import subprocess

def display_command(parts: list[str]) -> str:
    return subprocess.list2cmdline(parts) if __import__("os").name == "nt" else shlex.join(parts)

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stack-name", required=True)
    parser.add_argument("--region", required=True)
    parser.add_argument("--stage", default="demo")
    parser.add_argument("--yes", action="store_true", help="Run SAM build and deploy")
    parser.add_argument("--guided", action="store_true", help="Run sam deploy --guided")
    args = parser.parse_args()
    build = ["sam", "build", "--template-file", "template.yaml"]
    deploy = ["sam", "deploy", "--guided" if args.guided else "--no-confirm-changeset", "--stack-name", args.stack_name, "--region", args.region, "--capabilities", "CAPABILITY_IAM", "--parameter-overrides", f"StageName={args.stage}"]
    print("BILLING WARNING: KMS keys have a fixed monthly fee; optional WAF also has a fixed monthly fee. Deploy only in your team's own account, set an AWS Budget alert first, and run teardown afterwards.")
    print(display_command(build)); print(display_command(deploy))
    if not args.yes:
        print("Plan only. Add --yes to execute these commands.")
        return
    subprocess.run(build, check=True)
    subprocess.run(deploy, check=True)

if __name__ == "__main__":
    main()
