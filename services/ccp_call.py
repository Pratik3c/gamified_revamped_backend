import json
import os
import time
from dataclasses import dataclass
from pathlib import Path

import requests
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = PROJECT_ROOT / ".env"

if ENV_FILE.exists():
    load_dotenv(ENV_FILE)


SYNC_WAIT_SECONDS = 30
POLL_INTERVAL_SECONDS = 5
JOB_TIMEOUT_SECONDS = 300
REQUEST_TIMEOUT_SECONDS = 60


@dataclass(frozen=True)
class AgentWorkflow:
    name: str
    jobs_url: str
    client_id_env: str
    client_secret_env: str

    def credentials(self) -> tuple[str, str]:
        client_id = os.getenv(self.client_id_env)
        client_secret = os.getenv(self.client_secret_env)

        missing = [
            key
            for key, value in {
                self.client_id_env: client_id,
                self.client_secret_env: client_secret,
            }.items()
            if not value
        ]

        if missing:
            raise RuntimeError(
                f"Missing Agent configuration in .env: {', '.join(missing)}"
            )

        return client_id, client_secret


TREE_WORKFLOW = AgentWorkflow(
    name="Tree Generation",
    jobs_url=(
        "AGENT_ENDPOINT"
    ),
    client_id_env="AGENT_CLIENT_ID",
    client_secret_env="AGENT_CLIENT_SECRET",
)

def run_workflow(workflow: AgentWorkflow, inputs: dict) -> dict:
    """
    Run an Agent job and return the generated JSON payload.

    The job is started with a synchronous wait. If it is not finished by
    then, the runId is polled until the job completes or times out.
    """

    client_id, client_secret = workflow.credentials()
    headers = {
        "x-client-id": client_id,
        "x-client-secret": client_secret,
    }

    try:
        response = requests.post(
            workflow.jobs_url,
            params={"waitSeconds": SYNC_WAIT_SECONDS},
            headers=headers,
            json=inputs,
            timeout=REQUEST_TIMEOUT_SECONDS,
        )

        job = _read_job(response, workflow)

        deadline = time.monotonic() + JOB_TIMEOUT_SECONDS
        run_id = job.get("runId")

        while not job.get("isCompleted"):
            if not run_id or time.monotonic() > deadline:
                raise RuntimeError(
                    f"Agent {workflow.name} job did not complete in time."
                )

            time.sleep(POLL_INTERVAL_SECONDS)
            poll = requests.get(
                f"{workflow.jobs_url}/{run_id}",
                headers=headers,
                timeout=REQUEST_TIMEOUT_SECONDS,
            )
            job = _read_job(poll, workflow)

    except requests.RequestException as exc:
        raise RuntimeError(
            f"Could not reach Agent {workflow.name} service: {exc}"
        ) from exc

    if not job.get("success"):
        detail = job.get("error") or job.get("failure") or "unknown error"
        raise ValueError(f"Agent {workflow.name} job failed: {detail}")

    return _extract_payload(job, workflow)


def _read_job(response: requests.Response, workflow: AgentWorkflow) -> dict:
    if not response.ok:
        raise RuntimeError(
            f"Agent {workflow.name} request failed with HTTP "
            f"{response.status_code}: {response.text[:300]}"
        )

    body = response.json()

    # Responses arrive wrapped as {"statusCode", "message", "data": {...}}.
    if isinstance(body.get("data"), dict):
        return body["data"]

    return body


def _extract_payload(job: dict, workflow: AgentWorkflow) -> dict:
    output = job.get("output") or {}

    payload = (output.get("variables") or {}).get("payload")
    if isinstance(payload, dict):
        return payload

    text = output.get("text")
    if isinstance(text, str):
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, dict):
            return parsed

    raise ValueError(
        f"Agent {workflow.name} job completed without a JSON payload."
    )