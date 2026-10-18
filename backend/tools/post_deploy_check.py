"""After a front-end deploy: prove the site serves the new build and talks to the right API.

    python tools/post_deploy_check.py --site https://staging.madio.in --commit SHA --expect-env staging

Checks, with retries (a fresh Pages deploy and a sleeping free Render API both take a moment):
  1. GET /              -> 200 and the React root element;
  2. GET /version.json  -> the commit this pipeline built (written into the build by the workflow);
  3. GET /api/health    -> through the site's own /api proxy, the API reports the expected environment.
     Staging answering "production" (or the reverse) fails the pipeline: that is the cross-wiring the
     pipeline exists to prevent.
Read-only: no sign-in, nothing written. Standard library only.
"""
from __future__ import annotations

import argparse
import sys
import time

sys.path.insert(0, __import__("os").path.dirname(__file__))
from render_deploy import DeployError, http  # noqa: E402


def check(site: str, commit: str, expect: str, tries: int = 12, sleep=None) -> list[str]:
    sleep = sleep or time.sleep
    site = site.rstrip("/")
    done: list[str] = []
    problems = {}
    for _ in range(tries):
        if "page" not in done:
            status, body = http("GET", site + "/", timeout=30)
            if status == 200 and isinstance(body, str) and 'id="root"' in body:
                done.append("page")
            else:
                problems["page"] = f"GET / answered {status}"
        if "version" not in done:
            status, body = http("GET", site + "/version.json", {"Cache-Control": "no-cache"}, timeout=30)
            got = body.get("commit", "") if status == 200 and isinstance(body, dict) else ""
            if got == commit:
                done.append("version")
            else:
                problems["version"] = f"version.json has {got[:12] or status}, expected {commit[:12]}"
        if "api" not in done:
            status, body = http("GET", site + "/api/health", timeout=90)
            env = body.get("environment", "") if status == 200 and isinstance(body, dict) else ""
            if env == expect:
                done.append("api")
            elif env:
                raise DeployError(f"{site}/api reaches a '{env}' server, expected '{expect}'. Fix BACKEND_URL now.")
            else:
                problems["api"] = f"/api/health answered {status}"
        if len(done) == 3:
            return done
        sleep(15)
    raise DeployError("; ".join(v for k, v in problems.items() if k not in done))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--site", required=True)
    ap.add_argument("--commit", required=True)
    ap.add_argument("--expect-env", required=True, choices=["staging", "production"])
    ap.add_argument("--tries", type=int, default=12)
    args = ap.parse_args(argv)
    try:
        check(args.site, args.commit, args.expect_env, args.tries)
    except DeployError as e:
        print(f"::error::{args.site}: {e}")
        return 1
    print(f"{args.site}: serves {args.commit[:12]} and its /api is the {args.expect_env} API.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
