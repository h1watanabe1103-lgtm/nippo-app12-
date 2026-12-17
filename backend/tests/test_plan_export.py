import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from api import main


class BusinessPlanExcelExportTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "plan-export-test.db"
        self.db_patch = patch.object(main, "DB_PATH", self.db_path)
        self.db_patch.start()
        self.client_context = TestClient(main.app)
        self.client = self.client_context.__enter__()

        user_response = self.client.post("/users", json={"name": "Excel出力テスト"})
        self.assertEqual(user_response.status_code, 201)
        self.user_id = user_response.json()["id"]

    def tearDown(self):
        self.client_context.__exit__(None, None, None)
        self.db_patch.stop()
        self.temp_dir.cleanup()

    def make_plan(self):
        return {
            "targetDate": "2026-12-17",
            "userId": self.user_id,
            "proposalCount": 2,
            "resultCheckCount": 1,
            "priorityResponse": "問い合わせ対応",
            "slots": {
                "1": [
                    {
                        "id": "morning-1",
                        "category": "開発",
                        "taskName": "APIの実装",
                        "estimatedMinutes": 90,
                        "deadline": "午前中",
                        "remarks": "仕様を確認する",
                    },
                    {
                        "id": "morning-2",
                        "category": "",
                        "taskName": "",
                        "estimatedMinutes": None,
                        "deadline": "",
                        "remarks": "",
                    },
                ],
                "2": [
                    {
                        "id": "afternoon-1",
                        "category": "テスト",
                        "taskName": "動作確認",
                        "estimatedMinutes": 60,
                        "deadline": "15:00",
                        "remarks": "保存を確認する",
                    }
                ],
                "3": [],
            },
        }

    def test_export_writes_only_business_plan_values(self):
        response = self.client.post("/plans/export", json=self.make_plan())

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            response.headers["content-type"],
        )
        self.assertIn("業務計画書", response.headers["content-disposition"])

        workbook = load_workbook(BytesIO(response.content))
        try:
            self.assertGreaterEqual(len(workbook.worksheets), 2)
            if "業務計画書" in workbook.sheetnames:
                sheet = workbook["業務計画書"]
            else:
                sheet = workbook.worksheets[1]

            # 日付・氏名・業務予定日
            self.assertEqual(sheet["G3"].value, "：　2026年　12月　17日")
            self.assertEqual(sheet["G4"].value, "Excel出力テスト")
            self.assertEqual(sheet["B5"].value, "12月  18日に行なう業務です")

            # 午前の予定
            self.assertEqual(sheet["B7"].value, "開発")
            self.assertEqual(sheet["C7"].value, "APIの実装")
            self.assertEqual(sheet["D7"].value, "1時間30分")
            self.assertEqual(sheet["F7"].value, "午前中")
            self.assertEqual(sheet["G7"].value, "仕様を確認する")

            # 午後前半の予定
            self.assertEqual(sheet["B14"].value, "テスト")
            self.assertEqual(sheet["C14"].value, "動作確認")
            self.assertEqual(sheet["D14"].value, "1時間")
            self.assertEqual(sheet["F14"].value, "15:00")

            # 合計時間
            self.assertEqual(sheet["D28"].value, "2時間30分")

            # 予工数(E列)と完了有無(H列)は、すべて空欄のままにする。
            for first_row, last_row in ((7, 12), (14, 19), (21, 26)):
                for row in range(first_row, last_row + 1):
                    self.assertIsNone(sheet[f"E{row}"].value)
                    self.assertIsNone(sheet[f"H{row}"].value)

            # 値を消してもテンプレート側のセル書式は残す。
            self.assertTrue(sheet["E7"].has_style)
            self.assertTrue(sheet["H7"].has_style)
        finally:
            workbook.close()

    def test_export_returns_404_for_unknown_user(self):
        body = self.make_plan()
        body["userId"] = 99999
        response = self.client.post("/plans/export", json=body)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["error"], "選択された社員が見つかりません。")

    def test_export_rejects_invalid_plan(self):
        body = self.make_plan()
        body["slots"]["1"][0]["category"] = "存在しない分類"
        response = self.client.post("/plans/export", json=body)
        self.assertEqual(response.status_code, 400)
        self.assertIn("errors", response.json())


if __name__ == "__main__":
    unittest.main()
