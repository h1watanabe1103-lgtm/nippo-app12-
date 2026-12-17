import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from api import main


class BusinessPlanApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "plans-test.db"
        self.db_patch = patch.object(main, "DB_PATH", self.db_path)
        self.db_patch.start()
        self.client_context = TestClient(main.app)
        self.client = self.client_context.__enter__()

        user_response = self.client.post("/users", json={"name": "計画書テスト社員"})
        self.assertEqual(user_response.status_code, 201)
        self.user_id = user_response.json()["id"]

    def tearDown(self):
        self.client_context.__exit__(None, None, None)
        self.db_patch.stop()
        self.temp_dir.cleanup()

    def make_plan(self, target_date="2026-12-16"):
        return {
            "userId": self.user_id,
            "targetDate": target_date,
            "proposalCount": 3,
            "resultCheckCount": 2,
            "priorityResponse": "問い合わせ対応を優先する",
            "items": [
                {
                    "timeSlot": 0,
                    "category": "開発",
                    "taskName": "APIの実装",
                    "estimatedMinutes": 90,
                    "deadline": "午前中",
                    "remarks": "仕様を確認する",
                },
                {
                    "timeSlot": 1,
                    "category": "テスト",
                    "taskName": "動作確認",
                    "estimatedMinutes": 60,
                    "deadline": "15:00",
                    "remarks": "保存と取得を確認する",
                },
            ],
        }

    def test_save_get_and_update_plan(self):
        save_response = self.client.post("/plans", json=self.make_plan())
        self.assertEqual(save_response.status_code, 201)
        self.assertEqual(save_response.json()["mode"], "created")
        plan_id = save_response.json()["planId"]

        get_response = self.client.get(
            "/plans",
            params={"targetDate": "2026-12-16", "userId": self.user_id},
        )
        self.assertEqual(get_response.status_code, 200)
        plan = get_response.json()["plan"]
        self.assertEqual(plan["planId"], plan_id)
        self.assertEqual(plan["proposalCount"], 3)
        self.assertEqual(plan["items"][0]["taskName"], "APIの実装")
        self.assertEqual(plan["items"][1]["timeSlot"], 1)

        detail_response = self.client.get(f"/plans/{plan_id}")
        self.assertEqual(detail_response.status_code, 200)
        self.assertEqual(detail_response.json()["plan"]["priorityResponse"], "問い合わせ対応を優先する")

        updated_data = self.make_plan()
        updated_data["proposalCount"] = 4
        updated_data["items"] = [
            {
                "timeSlot": 2,
                "category": "確認",
                "taskName": "修正内容の確認",
                "estimatedMinutes": 30,
            }
        ]
        update_response = self.client.post("/plans", json=updated_data)
        self.assertEqual(update_response.status_code, 200)
        self.assertEqual(update_response.json()["mode"], "updated")
        self.assertEqual(update_response.json()["planId"], plan_id)

        updated_plan = self.client.get(
            "/plans",
            params={"targetDate": "2026-12-16", "userId": self.user_id},
        ).json()["plan"]
        self.assertEqual(updated_plan["proposalCount"], 4)
        self.assertEqual(len(updated_plan["items"]), 1)
        self.assertEqual(updated_plan["items"][0]["taskName"], "修正内容の確認")

    def test_list_plans_for_user(self):
        response = self.client.post("/plans", json=self.make_plan())
        self.assertEqual(response.status_code, 201)

        list_response = self.client.get("/plans", params={"userId": self.user_id})
        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(len(list_response.json()["plans"]), 1)
        self.assertEqual(list_response.json()["plans"][0]["itemCount"], 2)

    def test_copy_previous_day_plan(self):
        save_response = self.client.post("/plans", json=self.make_plan("2026-12-16"))
        self.assertEqual(save_response.status_code, 201)

        copy_response = self.client.post(
            "/plans/copy-previous",
            json={"userId": self.user_id, "targetDate": "2026-12-17"},
        )
        self.assertEqual(copy_response.status_code, 201)
        copied = copy_response.json()
        self.assertEqual(copied["sourceDate"], "2026-12-16")
        self.assertEqual(copied["targetDate"], "2026-12-17")
        self.assertEqual(copied["mode"], "created")

        get_response = self.client.get(
            "/plans",
            params={"targetDate": "2026-12-17", "userId": self.user_id},
        )
        copied_plan = get_response.json()["plan"]
        self.assertEqual(copied_plan["proposalCount"], 3)
        self.assertEqual(copied_plan["items"][0]["taskName"], "APIの実装")

    def test_copy_previous_day_returns_404_when_missing(self):
        response = self.client.post(
            "/plans/copy-previous",
            json={"userId": self.user_id, "targetDate": "2026-12-17"},
        )
        self.assertEqual(response.status_code, 404)

    def test_plan_validation_returns_422(self):
        invalid_data = self.make_plan()
        invalid_data["items"][0]["timeSlot"] = 3
        response = self.client.post("/plans", json=invalid_data)
        self.assertEqual(response.status_code, 422)

    def test_missing_user_returns_404(self):
        invalid_data = self.make_plan()
        invalid_data["userId"] = 99999
        response = self.client.post("/plans", json=invalid_data)
        self.assertEqual(response.status_code, 404)


if __name__ == "__main__":
    unittest.main()
