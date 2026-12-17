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
            "targetDate": target_date,
            "userId": self.user_id,
            "proposalCount": 3,
            "resultCheckCount": 2,
            "priorityResponse": "問い合わせ対応を優先する",
            "slots": {
                "1": [
                    {
                        "id": "row-morning-1",
                        "category": "開発",
                        "taskName": "APIの実装",
                        "estimatedMinutes": 90,
                        "deadline": "午前中",
                        "remarks": "仕様を確認する",
                    },
                    {
                        "id": "row-morning-2",
                        "category": "",
                        "taskName": "",
                        "estimatedMinutes": None,
                        "deadline": "",
                        "remarks": "",
                    },
                ],
                "2": [
                    {
                        "id": "row-afternoon-1",
                        "category": "テスト",
                        "taskName": "動作確認",
                        "estimatedMinutes": 60,
                        "deadline": "15:00",
                        "remarks": "保存と取得を確認する",
                    }
                ],
                "3": [
                    {
                        "id": "row-late-1",
                        "category": "",
                        "taskName": "",
                        "estimatedMinutes": None,
                        "deadline": "",
                        "remarks": "",
                    }
                ],
            },
        }

    def test_save_and_get_plan_with_legacy_response_shape(self):
        save_response = self.client.post("/plans", json=self.make_plan())
        self.assertEqual(save_response.status_code, 201)
        self.assertEqual(save_response.json()["message"], "業務計画を保存しました。")
        report_id = save_response.json()["reportId"]

        get_response = self.client.get(
            "/plans",
            params={"date": "2026-12-16", "userId": self.user_id},
        )
        self.assertEqual(get_response.status_code, 200)
        body = get_response.json()
        self.assertEqual(body["sourceDate"], "2026-12-16")
        self.assertEqual(body["targetDate"], "2026-12-16")
        self.assertFalse(body["isPrevious"])

        plan = body["plan"]
        self.assertEqual(plan["reportId"], report_id)
        self.assertEqual(plan["proposalCount"], 3)
        self.assertEqual(plan["resultCheckCount"], 2)
        self.assertEqual(plan["priorityResponse"], "問い合わせ対応を優先する")
        self.assertEqual(plan["slots"]["1"][0]["taskName"], "APIの実装")
        self.assertEqual(plan["slots"]["2"][0]["timeSlot"] if "timeSlot" in plan["slots"]["2"][0] else 2, 2)
        self.assertEqual(plan["slots"]["3"], [])
        # 空行はDBへ保存しないため、取得結果にも含まれません。
        self.assertEqual(len(plan["slots"]["1"]), 1)

    def test_update_plan_preserves_existing_daily_report(self):
        user_report = self.client.post(
            "/reports",
            json={
                "userId": self.user_id,
                "targetDate": "2026-12-16",
                "reflection": "日報の所感は残す",
                "items": [
                    {
                        "startTime": "09:00",
                        "endTime": "10:00",
                        "category": "開発",
                        "content": "日報側の作業",
                    }
                ],
            },
        )
        self.assertEqual(user_report.status_code, 201)
        report_id = user_report.json()["reportId"]

        first_save = self.client.post("/plans", json=self.make_plan())
        second_data = self.make_plan()
        second_data["proposalCount"] = 4
        second_data["slots"]["1"][0]["taskName"] = "修正後のAPI実装"
        second_save = self.client.post("/plans", json=second_data)

        self.assertEqual(first_save.status_code, 201)
        self.assertEqual(second_save.status_code, 201)
        self.assertEqual(second_save.json()["reportId"], report_id)

        daily_report = self.client.get(f"/reports/{report_id}").json()["report"]
        self.assertEqual(daily_report["reflection"], "日報の所感は残す")
        self.assertEqual(daily_report["items"][0]["content"], "日報側の作業")

        plan = self.client.get(
            "/plans",
            params={"date": "2026-12-16", "userId": self.user_id},
        ).json()["plan"]
        self.assertEqual(plan["proposalCount"], 4)
        self.assertEqual(plan["slots"]["1"][0]["taskName"], "修正後のAPI実装")

    def test_previous_source_returns_previous_calendar_day_without_saving(self):
        save_response = self.client.post("/plans", json=self.make_plan("2026-12-16"))
        self.assertEqual(save_response.status_code, 201)

        previous_response = self.client.get(
            "/plans",
            params={
                "date": "2026-12-17",
                "userId": self.user_id,
                "source": "previous",
            },
        )
        self.assertEqual(previous_response.status_code, 200)
        body = previous_response.json()
        self.assertTrue(body["isPrevious"])
        self.assertEqual(body["sourceDate"], "2026-12-16")
        self.assertEqual(body["targetDate"], "2026-12-17")
        self.assertEqual(body["plan"]["targetDate"], "2026-12-16")
        self.assertEqual(body["plan"]["slots"]["1"][0]["taskName"], "APIの実装")

        target_response = self.client.get(
            "/plans",
            params={"date": "2026-12-17", "userId": self.user_id},
        )
        self.assertIsNone(target_response.json()["plan"])

    def test_previous_source_returns_null_when_previous_plan_is_missing(self):
        response = self.client.get(
            "/plans",
            params={
                "date": "2026-12-17",
                "userId": self.user_id,
                "source": "previous",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()["plan"])
        self.assertEqual(response.json()["sourceDate"], "2026-12-16")
        self.assertTrue(response.json()["isPrevious"])

    def test_plan_validation_returns_400_with_field_errors(self):
        invalid_data = self.make_plan()
        invalid_data["slots"]["1"][0]["category"] = "存在しない分類"
        response = self.client.post("/plans", json=invalid_data)
        self.assertEqual(response.status_code, 400)
        self.assertIn("errors", response.json())

    def test_missing_user_returns_400(self):
        invalid_data = self.make_plan()
        invalid_data["userId"] = 99999
        response = self.client.post("/plans", json=invalid_data)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json()["error"],
            "選択された社員が見つかりません。",
        )

    def test_get_requires_date_and_user(self):
        response = self.client.get("/plans")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"], "提出日と氏名を指定してください。")

    def test_invalid_request_shape_returns_400(self):
        response = self.client.post(
            "/plans",
            json={"targetDate": "2026-12-16", "userId": self.user_id},
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"], "入力データの形式が正しくありません。")


if __name__ == "__main__":
    unittest.main()
