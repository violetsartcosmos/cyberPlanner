import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict

from app.main import app


# Verify Python reward spending against the disposable migrated PostgreSQL database.
# @returns None; assertions prove one concurrent redemption can consume the balance.
def test_python_reward_spending_cannot_overdraw():
    test_url = os.environ["TEST_DATABASE_URL"]
    test_name = conninfo_to_dict(test_url).get("dbname")
    app_name = conninfo_to_dict(os.environ["DATABASE_URL"]).get("dbname")
    if not test_name or not test_name.endswith("_test") or test_name == app_name:
        raise RuntimeError(
            "TEST_DATABASE_URL must be a disposable _test database "
            "different from the app database."
        )

    with psycopg.connect(test_url) as connection:
        balance = connection.execute(
            "SELECT COALESCE(SUM(amount), 0) FROM point_ledger"
        ).fetchone()[0]
        if balance <= 0:
            balance = 50
            connection.execute(
                """
                INSERT INTO point_ledger
                    (amount, entry_type, task_key)
                VALUES (%s, 'earn', %s)
                """,
                (balance, f"reward-test:{uuid4()}"),
            )

    previous_url = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = test_url
    try:
        with TestClient(app) as client:
            created = client.post(
                "/api/rewards",
                json={"title": "Concurrent reward", "cost": balance},
            )
            assert created.status_code == 201
            reward_id = created.json()["id"]

        def redeem() -> int:
            with TestClient(app) as concurrent_client:
                return concurrent_client.post(
                    f"/api/rewards/{reward_id}/redemptions"
                ).status_code

        with ThreadPoolExecutor(max_workers=2) as executor:
            first_attempt = executor.submit(redeem)
            second_attempt = executor.submit(redeem)
            statuses = [first_attempt.result(), second_attempt.result()]
        assert sorted(statuses) == [201, 409]

        with psycopg.connect(test_url) as connection:
            spend_rows = connection.execute(
                """
                SELECT COUNT(*)
                FROM point_ledger
                WHERE entry_type = 'spend' AND reward_id = %s
                """,
                (reward_id,),
            ).fetchone()
            assert spend_rows[0] == 1

        with TestClient(app) as client:
            assert client.delete(f"/api/rewards/{reward_id}").status_code == 204
    finally:
        if previous_url is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = previous_url
