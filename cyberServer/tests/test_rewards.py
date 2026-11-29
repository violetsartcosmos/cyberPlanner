from contextlib import nullcontext

from fastapi.testclient import TestClient

from app.database import get_connection
from app.main import app


class FakeCursor:
    def __init__(self, rows):
        self.rows = rows

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else None


class RewardConnection:
    def __init__(self, balance=100):
        self.balance = balance
        self.rewards = [
            {"id": "snacks", "title": "Snacks", "cost": 50, "deleted": False},
        ]
        self.inserts = []

    def transaction(self):
        return nullcontext()

    def execute(self, query, params=()):
        normalized_query = " ".join(query.split())
        if normalized_query.startswith("SELECT id, title, cost FROM rewards WHERE id"):
            reward = next(
                (
                    reward
                    for reward in self.rewards
                    if reward["id"] == params[0] and not reward["deleted"]
                ),
                None,
            )
            return FakeCursor(
                []
                if reward is None
                else [
                    {
                        "id": reward["id"],
                        "title": reward["title"],
                        "cost": reward["cost"],
                    }
                ]
            )
        if normalized_query.endswith("ORDER BY cost ASC, title ASC"):
            return FakeCursor(
                [
                    {
                        "id": reward["id"],
                        "title": reward["title"],
                        "cost": reward["cost"],
                    }
                    for reward in self.rewards
                    if not reward["deleted"]
                ]
            )
        if normalized_query.startswith("INSERT INTO rewards"):
            reward = {
                "id": params[0],
                "title": params[1],
                "cost": params[2],
                "deleted": False,
            }
            self.rewards.append(reward)
            return FakeCursor([{"id": reward["id"], "title": reward["title"], "cost": reward["cost"]}])
        if normalized_query.startswith("UPDATE rewards SET title"):
            reward = next(
                reward for reward in self.rewards if reward["id"] == params[2]
            )
            reward["title"] = params[0]
            reward["cost"] = params[1]
            return FakeCursor([{"id": reward["id"], "title": reward["title"], "cost": reward["cost"]}])
        if normalized_query.startswith("UPDATE rewards SET deleted = TRUE"):
            reward = next(
                (
                    reward
                    for reward in self.rewards
                    if reward["id"] == params[0] and not reward["deleted"]
                ),
                None,
            )
            if reward is not None:
                reward["deleted"] = True
            return FakeCursor([] if reward is None else [{"id": reward["id"]}])
        if normalized_query.startswith("SELECT COALESCE(SUM(amount)"):
            return FakeCursor([{"balance": self.balance}])
        if normalized_query.startswith("INSERT INTO point_ledger"):
            self.balance += params[0]
            self.inserts.append(params)
            return FakeCursor([])
        if normalized_query.startswith("SET TRANSACTION"):
            return FakeCursor([])
        raise AssertionError(f"Unexpected query: {normalized_query}")


def test_reward_crud_lists_creates_renames_reprices_and_soft_deletes():
    connection = RewardConnection()
    app.dependency_overrides[get_connection] = lambda: connection
    try:
        client = TestClient(app)
        assert client.get("/api/rewards").json() == [
            {"id": "snacks", "title": "Snacks", "cost": 50}
        ]
        created_response = client.post(
            "/api/rewards", json={"title": "  Game time  ", "cost": 100}
        )
        assert created_response.status_code == 201
        reward_id = created_response.json()["id"]
        assert created_response.json()["title"] == "Game time"

        updated_response = client.patch(
            f"/api/rewards/{reward_id}",
            json={"title": "Long game", "cost": 120},
        )
        assert updated_response.status_code == 200
        assert updated_response.json() == {
            "id": reward_id,
            "title": "Long game",
            "cost": 120,
        }

        assert client.delete(f"/api/rewards/{reward_id}").status_code == 204
        missing_response = client.get(f"/api/rewards/{reward_id}")
        assert missing_response.status_code == 404
        assert missing_response.json() == {
            "error": "That reward is not available."
        }
    finally:
        app.dependency_overrides.pop(get_connection, None)


def test_reward_redemption_matches_node_statuses_and_response():
    connection = RewardConnection(balance=100)
    app.dependency_overrides[get_connection] = lambda: connection
    try:
        client = TestClient(app)
        redeemed = client.post("/api/rewards/snacks/redemptions")
        assert redeemed.status_code == 201
        assert redeemed.json() == {"rewardId": "snacks", "balance": 50}
        assert connection.inserts == [(-50, "snacks", "Snacks")]

        insufficient = client.post("/api/rewards/snacks/redemptions")
        assert insufficient.status_code == 201
        assert insufficient.json() == {"rewardId": "snacks", "balance": 0}

        missing = client.post("/api/rewards/missing/redemptions")
        assert missing.status_code == 404
    finally:
        app.dependency_overrides.pop(get_connection, None)


def test_reward_redemption_returns_409_when_balance_is_too_low():
    connection = RewardConnection(balance=20)
    app.dependency_overrides[get_connection] = lambda: connection
    try:
        response = TestClient(app).post("/api/rewards/snacks/redemptions")
    finally:
        app.dependency_overrides.pop(get_connection, None)

    assert response.status_code == 409
    assert response.json() == {
        "error": "You need 30 more points for Snacks."
    }
    assert connection.inserts == []
