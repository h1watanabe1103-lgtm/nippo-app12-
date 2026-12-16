import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from starlette.responses import Response

from api import main


class DailyReportApiFlowTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test.db"
        self.db_patch = patch.object(main, "DB_PATH", self.db_path)
        self.db_patch.start()
        main.create_tables()

    def tearDown(self):
        self.db_patch.stop()
        self.temp_dir.cleanup()

    def test_create_get_and_list_daily_report(self):
        user = main.create_user(main.UserCreate(name="テスト社員"))
        report = main.DailyReportCreate(
            userId=user["id"],
            targetDate="2026-12-16",
            reflection="APIの確認を行いました。",
            items=[
                {
                    "startTime": "09:00",
                    "endTime": "10:30",
                    "category": "開発",
                    "content": "入力チェックのテスト",
                    "isCompleted": True,
                },
                {
                    "startTime": "11:00",
                    "endTime": "12:00",
                    "category": "テスト",
                    "content": "一覧APIの確認",
                },
            ],
        )
        created = main.create_report(report, Response())
        self.assertEqual(created["mode"], "created")
        self.assertEqual(created["summary"]["workMinutes"], 150)
        report_id = created["reportId"]

        detail = main.get_report(report_id)["report"]
        self.assertEqual(detail["targetDate"], "2026-12-16")
        self.assertEqual(len(detail["items"]), 2)
        self.assertEqual(detail["summary"]["idleMinutes"], 30)

        filtered = main.list_reports(target_date=date(2026, 12, 16), user_id=user["id"])
        self.assertIn("report", filtered)
        self.assertEqual(filtered["report"]["reportId"], report_id)

        listing = main.list_reports(target_date=None, user_id=user["id"])
        self.assertEqual(len(listing["reports"]), 1)
        self.assertEqual(listing["reports"][0]["item_count"], 2)

    def test_existing_report_is_updated(self):
        user = main.create_user(main.UserCreate(name="更新テスト"))
        first = main.DailyReportCreate(
            user_id=user["id"],
            target_date="2026-12-16",
            items=[{"start_time": "09:00", "end_time": "10:00", "category": "開発"}],
        )
        created = main.create_report(first, Response())
        second = main.DailyReportCreate(
            userId=user["id"],
            targetDate="2026-12-16",
            reflection="更新後",
            items=[{"startTime": "10:00", "endTime": "11:00", "category": "テスト"}],
        )
        updated = main.create_report(second, Response())
        self.assertEqual(updated["mode"], "updated")
        self.assertEqual(updated["reportId"], created["reportId"])
        saved = main.get_report(created["reportId"])["report"]
        self.assertEqual(saved["reflection"], "更新後")
        self.assertEqual(saved["items"][0]["category"], "テスト")


if __name__ == "__main__":
    unittest.main()
