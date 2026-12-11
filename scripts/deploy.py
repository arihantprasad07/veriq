from __future__ import annotations
import argparse
import os
from pathlib import Path
import shlex
import shutil
import subprocess

def display_command(parts: list[str]) -> str:
    return subprocess.list2cmdline(parts) if os.name == "nt" else shlex.join(parts)

def run_command(parts: list[str]) -> None:
    if os.name == "nt" and Path(parts[0]).suffix.lower() in {".cmd", ".bat"}:
        subprocess.run(display_command(parts), check=True, shell=True)
    else:
        subprocess.run(parts, check=True)

def main() -> None:
    parser = argparse.ArgumentParser(description="Deploy VerIQ")
    parser.add_argument("--stack-name", required=True)
    parser.add_argument("--region", required=True)
    parser.add_argument("--stage", default="demo")
    parser.add_argument("--yes", action="store_true", help="Run SAM build and deploy")
    parser.add_argument("--guided", action="store_true", help="Run sam deploy --guided")
    args = parser.parse_args()
    sam_path = shutil.which("sam")
    if not sam_path:
        raise SystemExit("AWS SAM CLI was not found in PATH")
    build = [sam_path, "build", "--template-file", "template.yaml"]
    deploy = [sam_path, "deploy", "--guided" if args.guided else "--no-confirm-changeset", "--stack-name", args.stack_name, "--region", args.region, "--capabilities", "CAPABILITY_IAM", "--parameter-overrides", f"StageName={args.stage}"]
    print("BILLING WARNING: KMS keys have a fixed monthly fee; optional WAF also has a fixed monthly fee. Deploy only in your team's own account, set an AWS Budget alert first, and run teardown afterwards.")
    print(display_command(build)); print(display_command(deploy))
    if not args.yes:
        print("Plan only. Add --yes to execute these commands.")
        return
    run_command(build)
    run_command(deploy)

if __name__ == "__main__":
    main()
