"""Check a disposable local container or verify a public deployment without writes."""

import argparse
import json
import re
import subprocess
import time
from contextlib import closing
from dataclasses import dataclass
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from http.cookies import SimpleCookie
from os import getenv
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Probe:
    status: str
    body: bytes = b""

    def json(self) -> object:
        try:
            return json.loads(self.body)
        except ValueError:
            return None


def probe(base_url: str, path: str, deadline: float, method: str = "GET") -> Probe:
    timeout = min(5, deadline - time.monotonic())
    if timeout <= 0:
        return Probe("deadline reached")
    try:
        result = subprocess.run(
            [
                "curl",
                "--disable",
                "--silent",
                "--connect-timeout",
                "2",
                "--max-time",
                f"{timeout:.3f}",
                "--max-filesize",
                "1048576",
                "--header",
                "Cache-Control: no-cache",
                "--request",
                method,
                "--write-out",
                "\n%{http_code}",
                base_url + path,
            ],
            capture_output=True,
            timeout=timeout + 0.25,
        )
    except subprocess.TimeoutExpired:
        return Probe("request timed out")

    body, _, status = result.stdout.rpartition(b"\n")
    if result.returncode:
        http_status = f", HTTP {status.decode()}" if status.isdigit() and status != b"000" else ""
        return Probe(f"curl exit {result.returncode}{http_status}")
    return Probe(status.decode(), body)


def read_version(probe_result: Probe) -> str | None:
    body = probe_result.json()
    if probe_result.status == "200" and isinstance(body, dict):
        version = body.get("version")
        if isinstance(version, str) and re.fullmatch(r"(?:[0-9a-f]{40}|local)", version):
            return version
    return None


def counter_value(probe_result: Probe) -> int | None:
    body = probe_result.json()
    if probe_result.status == "200" and isinstance(body, dict) and set(body) == {"value"}:
        value = body["value"]
        if type(value) is int and value >= 0:
            return value
    return None


def auth_enabled(probe_result: Probe) -> bool | None:
    body = probe_result.json()
    if (
        probe_result.status == "200"
        and isinstance(body, dict)
        and type(body.get("enabled")) is bool
        and body.get("authenticated") is False
    ):
        return body["enabled"]
    return None


def wait_for_release(base_url: str, expected_sha: str, deadline: float, *, public: bool) -> bool:
    observed_version = "unavailable"
    statuses = {}
    previous_message = None
    while time.monotonic() < deadline:
        health = probe(base_url, "/api/health", deadline)
        version = probe(base_url, "/api/version", deadline)
        current_version = read_version(version)
        observed_version = current_version or observed_version
        statuses.update(health=health.status, version=version.status)

        if (
            health.status == "200"
            and health.json() == {"status": "healthy"}
            and current_version == expected_sha
        ):
            if not public:
                return True
            frontend = probe(base_url, "/", deadline)
            auth = probe(base_url, "/api/auth/status", deadline)
            counter = probe(base_url, "/api/counter", deadline)
            statuses.update(frontend=frontend.status, auth=auth.status, counter=counter.status)
            enabled = auth_enabled(auth)
            if (
                frontend.status == "200"
                and b"<app-root" in frontend.body
                and (
                    (enabled is True and counter.status == "401")
                    or (enabled is False and counter_value(counter) is not None)
                )
            ):
                return True

        message = f"Waiting for {expected_sha}; last observed {observed_version}; HTTP: {statuses}"
        if message != previous_message:
            print(message, flush=True)
            previous_message = message
        time.sleep(max(0, min(3, deadline - time.monotonic())))

    print(
        f"Verification timed out. Expected {expected_sha}; last observed {observed_version}; "
        f"last HTTP status: {statuses}."
    )
    return False


def smoke_test(base_url: str, deadline: float) -> bool:
    frontend = probe(base_url, "/", deadline)
    if frontend.status != "200" or b"<app-root" not in frontend.body:
        print(f"Angular frontend check failed (HTTP {frontend.status}).")
        return False
    enabled = auth_enabled(probe(base_url, "/api/auth/status", deadline))
    if enabled is None:
        print("Authentication status check failed.")
        return False
    if enabled:
        return authenticated_smoke(base_url, deadline)

    for method, path, expected in (
        ("GET", "/api/counter", 0),
        ("POST", "/api/counter/increment", 1),
        ("GET", "/api/counter", 1),
    ):
        result = probe(base_url, path, deadline, method)
        value = counter_value(result)
        if value != expected:
            print(f"{method} {path}: expected {expected}, got {value} (HTTP {result.status}).")
            return False
    return True


def authenticated_smoke(base_url: str, deadline: float) -> bool:
    code = getenv("DEMO_ACCESS_CODE")
    if not code:
        print("Authenticated local smoke requires a temporary DEMO_ACCESS_CODE.")
        return False
    if probe(base_url, "/api/counter", deadline).status != "401":
        print("The unauthenticated counter was not rejected.")
        return False
    url = urlsplit(base_url)
    connection = HTTPSConnection if url.scheme == "https" else HTTPConnection
    try:
        with closing(
            connection(url.hostname, url.port, timeout=min(5, deadline - time.monotonic()))
        ) as client:
            client.request(
                "POST",
                url.path + "/api/auth/login",
                json.dumps({"access_code": code}),
                {"Content-Type": "application/json"},
            )
            login = client.getresponse()
            cookie = SimpleCookie(login.getheader("Set-Cookie", ""))
            login.read()
            session = cookie.get("ready_room_session")
            if login.status != 200 or not session:
                print(f"Local sign-in failed (HTTP {login.status}).")
                return False
            headers = {"Cookie": f"{session.key}={session.coded_value}"}
            for method, path, expected in (
                ("GET", "/api/counter", 0),
                ("POST", "/api/counter/increment", 1),
                ("GET", "/api/counter", 1),
            ):
                client.request(method, url.path + path, headers=headers)
                result = client.getresponse()
                if counter_value(Probe(str(result.status), result.read())) != expected:
                    print(f"{method} {path}: expected {expected} (HTTP {result.status}).")
                    return False
    except OSError, HTTPException, ValueError:
        print("Authenticated local smoke could not complete.")
        return False
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("smoke", "deployment"))
    parser.add_argument("base_url")
    parser.add_argument("expected_sha")
    parser.add_argument("--timeout", type=int, default=300, metavar="SECONDS")
    args = parser.parse_args()

    url = urlsplit(args.base_url)
    if url.scheme not in {"http", "https"} or not url.hostname or url.username is not None:
        parser.error("Base URL must be an HTTP(S) URL without credentials.")
    if url.query or url.fragment:
        parser.error("Base URL must not include a query or fragment.")
    public = args.mode == "deployment"
    if not public and url.hostname not in {"127.0.0.1", "::1", "localhost"}:
        parser.error("Counter mutation smoke tests require a loopback URL.")
    if not re.fullmatch(r"[0-9a-f]{40}", args.expected_sha):
        parser.error("Expected version must be a full Git SHA.")
    if not 1 <= args.timeout <= 300:
        parser.error("Timeout must be between 1 and 300 seconds.")

    base_url = args.base_url.rstrip("/")
    deadline = time.monotonic() + args.timeout
    if not wait_for_release(base_url, args.expected_sha, deadline, public=public):
        return 1
    if not public and not smoke_test(base_url, deadline):
        return 1
    print(f"{args.mode.capitalize()} verification passed for {args.expected_sha}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
