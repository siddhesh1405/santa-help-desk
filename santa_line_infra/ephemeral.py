"""Provision one Atlas ephemeral cluster, saving secrets before waiting for readiness."""

import argparse
import json
import os
from pathlib import Path
import random
import re
import sys
import time
import tempfile
from datetime import datetime, timezone

import httpx
from dotenv import load_dotenv

API = "https://cloud.mongodb.com/api/atlas/v2/unauth/ephemeralClusters"
HEADERS = {"Accept": "application/vnd.atlas.preview+json"}
DEFAULT_FILE = ".secrets/ephemeral-cluster.json"


class ProvisionError(RuntimeError):
    def __init__(self, message, *, retry_safe=False):
        super().__init__(message)
        self.retry_safe = retry_safe


def request(client, method, url, *, deadline, sleep=time.sleep, **kwargs):
    """Retry only explicit 429s. A failed POST transport may already have created a cluster."""
    attempt = 0
    while time.monotonic() < deadline:
        try:
            response = client.request(method, url, headers=HEADERS,
                                      timeout=min(30, max(.01, deadline - time.monotonic())), **kwargs)
        except httpx.TransportError:
            raise ProvisionError("Network failure; creation outcome may be unknown. No automatic retry.") from None
        if response.status_code == 429:
            try:
                wait = max(0, float(response.headers.get("Retry-After", 2 ** min(attempt, 6))))
            except ValueError:
                wait = 2 ** min(attempt, 6)
            wait += random.uniform(0, 1)
            if time.monotonic() + wait >= deadline:
                raise ProvisionError("Atlas creation/status rate limit (429); retry later. No credentials printed.", retry_safe=True)
            sleep(wait)
            attempt += 1
            continue
        if not response.is_success:
            raise ProvisionError(f"Atlas HTTP {response.status_code}; retry provisioning when the service is available. No connection string is required.",
                                 retry_safe=400 <= response.status_code < 500 and response.status_code != 408)
        return response
    raise ProvisionError("Atlas provisioning deadline exceeded.")


def provision(client, output: Path, name: str, *, timeout=300, resume=False, sleep=time.sleep):
    deadline = time.monotonic() + timeout
    if resume:
        data = read_credentials(output)
    else:
        output.parent.mkdir(parents=True, exist_ok=True)
        # Reserve the output BEFORE creating a cluster; never overwrite another attendee's secrets.
        fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(fd, "w") as secret_file:
                response = request(client, "POST", API + ":create", deadline=deadline,
                                   sleep=sleep, json={"clusterName": name})
                # Persist the only unredacted create response even if its schema changes.
                secret_file.write(response.text)
                secret_file.flush()
                os.fsync(secret_file.fileno())
                data = response.json()
        except ProvisionError as exc:
            if exc.retry_safe:
                output.unlink()  # Atlas explicitly refused creation; let a later run retry.
            raise
    validate_credentials(data)
    status = data.get("status")
    if resume:
        response = request(client, "GET", API + "/" + data["clusterId"], deadline=deadline, sleep=sleep)
        status = response.json().get("status")
    while status != "ACTIVE":
        if status != "PROVISIONING":
            raise ProvisionError("Saved cluster is paused or unavailable. Open the claim link in the private file to retain it; no replacement was created.")
        if time.monotonic() + 5 >= deadline:
            raise ProvisionError("Readiness timed out. Secrets saved; use --resume with the same --output.")
        sleep(5)
        response = request(client, "GET", API + "/" + data["clusterId"],
                           deadline=deadline, sleep=sleep)
        # GET redacts the password. Never replace the create response with it.
        status = response.json().get("status")
    data["status"] = "ACTIVE"
    save_credentials(output, data)
    return data


def credentials_path() -> Path:
    return Path(os.environ.get("MONGODB_EPHEMERAL_FILE", "").strip() or DEFAULT_FILE)


def validate_credentials(data):
    if not isinstance(data, dict) or not all(isinstance(data.get(k), str) and data[k]
            for k in ("connectionString", "clusterId", "claimUrl", "expiresAt")):
        raise ProvisionError("Incomplete private cluster file. Retry make provision-cluster to resume; do not recreate blindly.")
    if not re.fullmatch(r"[A-Za-z0-9-]+", data["clusterId"]) or not data["connectionString"].startswith("mongodb+srv://"):
        raise ProvisionError("Invalid private cluster credentials. Inspect the saved provisioning response.")
    try:
        expires = datetime.fromisoformat(data["expiresAt"].replace("Z", "+00:00"))
        if expires.tzinfo is None:
            raise ValueError
    except ValueError:
        raise ProvisionError("Invalid cluster expiry in the private provisioning response.") from None


def read_credentials(path):
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        raise ProvisionError("Private cluster file is incomplete or unreadable. Another startup may be provisioning; wait and retry. Do not overwrite it after an ambiguous creation failure.") from None
    validate_credentials(data)
    return data


def save_credentials(path, data):
    # Atomic refresh preserves the original POST password; GET responses redact it.
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".cluster-")
    try:
        with os.fdopen(fd, "w") as output:
            json.dump(data, output)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def ready_credentials(data):
    expires = datetime.fromisoformat(data["expiresAt"].replace("Z", "+00:00"))
    return data.get("status") == "ACTIVE" and expires > datetime.now(timezone.utc)


def ensure_cluster(*, output=None, name="santa-line", timeout=300, client=None, sleep=time.sleep):
    """Create once; reuse ready credentials or resume a saved provisioning attempt."""
    path = Path(output) if output is not None else credentials_path()
    if path.exists():
        data = read_credentials(path)
        if ready_credentials(data):
            return data
    if client is None:
        with httpx.Client(timeout=30) as owned:
            return ensure_cluster(output=path, name=name, timeout=timeout, client=owned, sleep=sleep)
    try:
        return provision(client, path, name, timeout=timeout, resume=path.exists(), sleep=sleep)
    except OSError:
        raise ProvisionError("Could not save private cluster credentials. Check file permissions or another running startup; no credentials were printed.") from None


def application_uri(*, auto_provision=False):
    # Legacy developer override; attendees never need to supply a connection string.
    explicit = os.environ.get("MONGODB_URI", "").strip()
    if explicit:
        return explicit
    if auto_provision:
        return ensure_cluster()["connectionString"]
    path = credentials_path()
    return read_credentials(path)["connectionString"] if path.exists() else None


def resolve_test_uri(*, auto_provision=False):
    explicit = os.environ.get("MONGODB_TEST_URI", "").strip()
    if explicit:
        return explicit
    if auto_provision:
        return ensure_cluster()["connectionString"]
    path = credentials_path()
    if path.exists():
        data = read_credentials(path)
        if ready_credentials(data):
            return data["connectionString"]
    return None


def main():
    load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", default="santa-line")
    parser.add_argument("--output", type=Path, default=credentials_path())
    parser.add_argument("--timeout", type=float, default=300)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*", args.name) or args.timeout <= 0:
        parser.error("Use an alphanumeric/hyphen cluster name and a positive timeout.")
    try:
        with httpx.Client(timeout=30) as client:
            if args.resume:
                provision(client, args.output, args.name, timeout=args.timeout, resume=True)
            else:
                ensure_cluster(output=args.output, name=args.name, timeout=args.timeout, client=client)
    except (ProvisionError, OSError, ValueError) as exc:
        # Paths / HTTP response bodies can contain secrets; only known sanitized errors are shown.
        message = str(exc) if isinstance(exc, ProvisionError) else type(exc).__name__
        print(f"Provisioning stopped: {message}", file=sys.stderr)
        return 1
    print("Cluster ACTIVE. Credentials and claim details are in your private output file.")
    print("The app and live tests reuse the saved credentials automatically. No connection string to copy.")
    print("For a custom output path, set MONGODB_EPHEMERAL_FILE. Never commit or project this file.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
