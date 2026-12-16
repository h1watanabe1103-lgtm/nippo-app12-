import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from api import main


class HttpApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "http-test.db"
        self.db_patch = patch.object(main, "DB_PATH", self.db_path)
        self.db_patch.start()
        self.client_context = TestClient(main.app)
        self.client = self.client_context.__enter__()

    def tearDown(self):
        self.client_context.__exit__(None, None, None)
        self.db_patch.stop()
        self.temp_dir.cleanup()

    def test_swagger_api_save_get_list(self):
        user_response = self.client.post("/users", json={"name": "Swagger確認用"})
        self.assertEqual(user_response.status_code, 201)
        user_id = user_response.json()["id"]

        save_response = self.client.post(
            "/reports",
            json={
                "userId": user_id,
                "targetDate": "2026-12-16",
                "reflection": "Swaggerから登録",
                "items": [
                    {
                        "startTime": "09:00",
                        "endTime": "10:00",
                        "category": "開発",
                        "content": "APIテスト",
                        "isCompleted": True,
                    }
                ],
            },
        )
        self.assertEqual(save_response.status_code, 201)
        report_id = save_response.json()["reportId"]

        # 同じ社員・日付で再度保存すると更新扱いになり、HTTP 200になります。
        update_response = self.client.post(
            "/reports",
            json={
                "userId": user_id,
                "targetDate": "2026-12-16",
                "reflection": "更新テスト",
                "items": [
                    {
                        "startTime": "10:00",
                        "endTime": "11:00",
                        "category": "テスト",
                    }
                ],
            },
        )
        self.assertEqual(update_response.status_code, 200)

        detail_response = self.client.get(f"/reports/{report_id}")
        self.assertEqual(detail_response.status_code, 200)
        self.assertEqual(detail_response.json()["report"]["items"][0]["startTime"], "10:00")

        list_response = self.client.get("/reports")
        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(len(list_response.json()["reports"]), 1)

        filtered_response = self.client.get(
            "/reports",
            params={"targetDate": "2026-12-16", "userId": user_id},
        )
        self.assertEqual(filtered_response.status_code, 200)
        self.assertEqual(filtered_response.json()["report"]["reportId"], report_id)

    def test_validation_error_returns_422(self):
        user_response = self.client.post("/users", json={"name": "入力チェック用"})
        user_id = user_response.json()["id"]
        response = self.client.post(
            "/reports",
            json={
                "userId": user_id,
                "targetDate": "2026-12-16",
                "items": [
                    {"startTime": "09:10", "endTime": "10:00", "category": "開発"}
                ],
            },
        )
        self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    unittest.main()
