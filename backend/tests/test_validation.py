import pytest
from pydantic import ValidationError

from api.main import DailyReportCreate, WorkItemCreate, calculate_summary


def make_item(start="09:00", end="10:00"):
    return WorkItemCreate(
        start_time=start,
        end_time=end,
        category="開発",
    )


def make_report(items):
    return DailyReportCreate(
        user_id=1,
        target_date="2026-12-16",
        items=items,
    )


# 作業時間の合計が正しく計算されるか確認する
def test_calculate_summary():
    result = calculate_summary(
        [
            make_item("09:00", "10:00"),
            make_item("11:00", "12:30"),
        ],
        early_minutes=15,
        overtime_minutes=30,
        late_early_out_minutes=15,
    )

    assert result["workMinutes"] == 150
    assert result["workTime"] == "2時間30分"
    assert result["earlyOvertimeMinutes"] == 45
    assert result["netWorkMinutes"] == 0
    assert result["netWorkTime"] == "0時間00分"
    assert result["idleMinutes"] == 0
    assert result["idleTime"] == "0時間00分"


# 作業時間が重なっている場合はエラーになるか確認する
def test_rejects_overlapping_items():
    with pytest.raises(ValidationError):
        make_report(
            [
                make_item("09:00", "10:00"),
                make_item("09:45", "10:30"),
            ]
        )


# 8:00より前、または20:00より後の時刻はエラーになるか確認する
def test_rejects_time_outside_work_range():
    with pytest.raises(ValidationError):
        make_item("07:45", "09:00")

    with pytest.raises(ValidationError):
        make_item("19:00", "20:15")


# 15分単位ではない時刻はエラーになるか確認する
def test_rejects_time_not_on_15_minute_boundary():
    with pytest.raises(ValidationError):
        make_item("09:10", "10:00")
