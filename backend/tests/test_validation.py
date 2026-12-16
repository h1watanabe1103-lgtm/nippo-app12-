import unittest
from datetime import date
from pydantic import ValidationError

from api.main import DailyReportCreate, WorkItemCreate, calculate_summary


def make_item(start="09:00", end="10:00"):
    return WorkItemCreate(start_time=start, end_time=end, category="開発")


class DailyReportValidationTests(unittest.TestCase):
    def make_report(self, items, **kwargs):
        values = {
            "user_id": 1,
            "target_date": date(2026, 12, 16),
            "items": items,
        }
        values.update(kwargs)
        return DailyReportCreate(**values)

    def test_accepts_valid_item(self):
        report = self.make_report([make_item("08:00", "20:00")])
        self.assertEqual(len(report.items), 1)

    def test_rejects_time_outside_0800_to_2000(self):
        with self.assertRaises(ValidationError):
            make_item("07:45", "09:00")
        with self.assertRaises(ValidationError):
            make_item("19:00", "20:15")

    def test_rejects_time_not_on_15_minute_boundary(self):
        with self.assertRaises(ValidationError):
            make_item("09:10", "10:00")

    def test_rejects_start_after_end(self):
        with self.assertRaises(ValidationError):
            make_item("10:00", "09:00")

    def test_rejects_overlapping_items(self):
        with self.assertRaises(ValidationError):
            self.make_report([make_item("09:00", "10:00"), make_item("09:45", "10:30")])

    def test_allows_adjacent_items(self):
        report = self.make_report([make_item("09:00", "10:00"), make_item("10:00", "11:00")])
        self.assertEqual(len(report.items), 2)

    def test_rejects_empty_items(self):
        with self.assertRaises(ValidationError):
            self.make_report([])

    def test_summary(self):
        result = calculate_summary(
            [make_item("09:00", "10:00"), make_item("11:00", "12:30")],
            early_minutes=15,
            overtime_minutes=30,
            late_early_out_minutes=15,
        )
        self.assertEqual(result["workMinutes"], 150)
        self.assertEqual(result["earlyOvertimeMinutes"], 45)
        self.assertEqual(result["netWorkMinutes"], 135)
        self.assertEqual(result["idleMinutes"], 60)
        self.assertEqual(result["workTime"], "2時間30分")


if __name__ == "__main__":
    unittest.main()
