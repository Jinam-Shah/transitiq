"""Commute Guard (D-039): ask the API to check saved trips, and send the weekly email.

transitiq_commute_guard   every 15 minutes: trips leaving in the next 10-75 minutes are checked
                          against live MBTA alerts; riders get a push and/or email if needed
transitiq_weekly_digest   Sundays 6 pm Boston time: each rider who asked gets their week ahead

Both call the API's internal endpoints with TRANSITIQ_GUARD_TOKEN (from .env); the API holds
the timetable and the model, so the work happens there. Standard library only.
"""

from __future__ import annotations

import json
import os
import urllib.request
from datetime import timedelta

import pendulum

from airflow.providers.standard.operators.python import PythonOperator
from airflow.sdk import DAG

API = os.environ.get("TRANSITIQ_GUARD_API_URL", "http://api:8000")
START = pendulum.datetime(2026, 12, 1, tz="America/New_York")


def call_guard(path: str) -> dict:
    token = os.environ.get("TRANSITIQ_GUARD_TOKEN")
    if not token:
        raise RuntimeError("set TRANSITIQ_GUARD_TOKEN in .env (see .env.example)")
    if not API.startswith(("http://", "https://")):
        raise RuntimeError(f"TRANSITIQ_GUARD_API_URL must be http(s): {API!r}")
    url = f"{API}/internal/guard/{path}"
    request = urllib.request.Request(url, method="POST", headers={"X-Guard-Token": token})  # noqa: S310
    with urllib.request.urlopen(request, timeout=300) as response:  # noqa: S310 (scheme checked)
        report = json.load(response)
    summary = {k: v for k, v in report.items() if k != "preview"}
    print(json.dumps(summary, indent=2, default=str))
    if "error" in report:
        raise RuntimeError(report["error"])
    return summary


with DAG(
    dag_id="transitiq_commute_guard",
    description="Check saved trips against live MBTA alerts and notify riders",
    schedule="*/15 * * * *",
    start_date=START,
    catchup=False,
    max_active_runs=1,
    default_args={"owner": "transitiq", "retries": 1, "retry_delay": timedelta(minutes=2)},
    tags=["transitiq", "guard"],
    doc_md=__doc__,
) as guard:
    PythonOperator(
        task_id="check_trips",
        python_callable=call_guard,
        op_args=["run"],
        execution_timeout=timedelta(minutes=10),
    )

with DAG(
    dag_id="transitiq_weekly_digest",
    description="Email each rider who asked for it their week ahead on the T",
    schedule="0 18 * * 0",
    start_date=START,
    catchup=False,
    max_active_runs=1,
    default_args={"owner": "transitiq", "retries": 2, "retry_delay": timedelta(minutes=10)},
    tags=["transitiq", "guard", "weekly"],
    doc_md=__doc__,
) as weekly:
    PythonOperator(
        task_id="weekly_email",
        python_callable=call_guard,
        op_args=["weekly"],
        execution_timeout=timedelta(minutes=20),
    )
