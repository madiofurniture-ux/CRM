"""Deploy one exact commit of the API to Render and wait until it is live (used by the deploy workflows).

    RENDER_DEPLOY_HOOK=... python tools/render_deploy.py --commit SHA --api https://madio-crm-api-staging.onrender.com \
        --expect-env staging [--service-id srv-...] [--timeout 1500]

1. POSTs the service's Deploy Hook with ?ref=SHA, so Render builds the commit CI tested, not whatever the branch
   holds by then. The hook URL carries a key: it is read from the environment and never printed.
2. Waits for that deploy: through the Render API when RENDER_API_KEY and --service-id are given (a failed build stops
   the wait at once), otherwise through GET /api/ready, whose `commit` needs READY_TOKEN (the same value as on Render).
3. Checks GET /api/health reports the expected environment, so a staging deploy can never pass while talking to a
   production server (or the other way round).
Exit 0 only when all of that holds. Standard library only.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

RENDER_API = "https://api.render.com/v1"
DONE_OK = {"live"}
DONE_BAD = {"build_failed", "update_failed", "canceled", "deactivated", "pre_deploy_failed"}


class DeployError(RuntimeError):
    pass


def http(method: str, url: str, headers: dict | None = None, timeout: int = 60) -> tuple[int, dict | str]:
    req = urllib.request.Request(url, method=method, headers=headers or {}, data=b"" if method == "POST" else None)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            status, raw = r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read().decode("utf-8", "replace")
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        return 0, str(e)
    try:
        return status, json.loads(raw)
    except ValueError:
        return status, raw


def hook_url(hook: str, commit: str) -> str:
    parts = urllib.parse.urlsplit(hook)
    if parts.scheme != "https" or not parts.netloc.endswith("render.com"):
        raise DeployError("The deploy hook must be an https://api.render.com/deploy/... URL")
    query = urllib.parse.parse_qsl(parts.query) + [("ref", commit)]
    return urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode(query)))


def trigger(hook: str, commit: str) -> str:
    status, body = http("POST", hook_url(hook, commit))
    if status not in (200, 201, 202):
        raise DeployError(f"Render refused the deploy hook (HTTP {status})")      # body may echo the URL: not printed
    return (body.get("deploy") or {}).get("id", "") if isinstance(body, dict) else ""


def wait_render(service_id: str, deploy_id: str, api_key: str, timeout: int, sleep=None, clock=None) -> None:
    sleep, clock = sleep or time.sleep, clock or time.time
    end = clock() + timeout
    last = ""
    while clock() < end:
        status, body = http("GET", f"{RENDER_API}/services/{service_id}/deploys/{deploy_id}",
                            {"Authorization": f"Bearer {api_key}", "Accept": "application/json"})
        state = body.get("status", "") if isinstance(body, dict) else ""
        if status == 200 and state != last:
            print(f"  Render deploy {deploy_id}: {state}")
            last = state
        if state in DONE_OK:
            return
        if state in DONE_BAD:
            raise DeployError(f"Render deploy {deploy_id} ended {state}: see the service's Events in the dashboard")
        sleep(15)
    raise DeployError(f"Render deploy {deploy_id} was not live after {timeout}s (last status {last or 'unknown'})")


def wait_commit(api: str, commit: str, ready_token: str, timeout: int, sleep=None, clock=None) -> None:
    sleep, clock = sleep or time.sleep, clock or time.time
    end = clock() + timeout
    seen = ""
    while clock() < end:
        status, body = http("GET", f"{api}/api/ready", {"X-Ready-Token": ready_token}, timeout=90)
        seen = body.get("commit", "") if status == 200 and isinstance(body, dict) else seen
        if seen and commit.startswith(seen):
            return
        sleep(20)
    raise DeployError(f"{api} still runs {seen or 'an unknown commit'} after {timeout}s, not {commit[:12]}")


def check_env(api: str, expect: str, tries: int = 10, sleep=None) -> None:
    sleep = sleep or time.sleep
    got = ""
    for _ in range(tries):                                   # a free Render service can take a minute to wake up
        status, body = http("GET", f"{api}/api/health", timeout=90)
        if status == 200 and isinstance(body, dict):
            got = body.get("environment", "")
            if got == expect:
                return
            raise DeployError(f"{api} says it is '{got}', expected '{expect}': wrong server for this pipeline")
        sleep(15)
    raise DeployError(f"{api}/api/health did not answer")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--commit", required=True)
    ap.add_argument("--api", required=True, help="the service's public https URL")
    ap.add_argument("--expect-env", required=True, choices=["staging", "production"])
    ap.add_argument("--service-id", default="")
    ap.add_argument("--timeout", type=int, default=1500)
    args = ap.parse_args(argv)
    hook = os.environ.get("RENDER_DEPLOY_HOOK", "").strip()
    api_key = os.environ.get("RENDER_API_KEY", "").strip()
    ready_token = os.environ.get("READY_TOKEN", "").strip()
    api = args.api.rstrip("/")
    try:
        if len(args.commit) != 40:
            raise DeployError("--commit must be a full 40-character SHA")
        if not hook:
            raise DeployError("RENDER_DEPLOY_HOOK is not set")
        deploy_id = trigger(hook, args.commit)
        print(f"Render deploy of {args.commit[:12]} started{f' ({deploy_id})' if deploy_id else ''}.")
        if api_key and args.service_id and deploy_id:
            wait_render(args.service_id, deploy_id, api_key, args.timeout)
        elif ready_token:
            wait_commit(api, args.commit, ready_token, args.timeout)
        else:
            raise DeployError("Cannot confirm the deploy: set RENDER_API_KEY (+ service id) or READY_TOKEN")
        check_env(api, args.expect_env)
        print(f"API live on {args.commit[:12]} and reports environment '{args.expect_env}'.")
    except DeployError as e:
        print(f"::error::{e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
