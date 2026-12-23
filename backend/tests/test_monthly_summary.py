import pytest
from openpyxl import load_workbook

from api import main


def add_report(conn, user_id, target_date, items):
    cursor = conn.execute(
        """
        INSERT INTO daily_reports (user_id, target_date)
        VALUES (?, ?)
        """,
        (user_id, target_date),
    )
    report_id = cursor.lastrowid

    for item in items:
        conn.execute(
            """
            INSERT INTO report_items (
                daily_report_id,
                start_time,
                end_time,
                category,
                content
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (report_id, item[0], item[1], item[2], item[3]),
        )


@pytest.fixture
def monthly_db(tmp_path, monkeypatch):
    db_path = tmp_path / "monthly-test.db"
    monkeypatch.setattr(main, "DB_PATH", db_path)
    main.create_tables()

    conn = main.get_connection()

    conn.execute("INSERT INTO users (name) VALUES (?)", ("青木",))
    conn.execute("INSERT INTO users (name) VALUES (?)", ("佐藤",))

    # 11月分の作業
    add_report(
        conn,
        1,
        "2026-11-01",
        [
            ("09:00", "10:00", "開発", "画面修正"),
            ("10:00", "11:00", "会議", "定例会議"),
            ("11:00", "11:30", "開発", "テスト"),
        ],
    )
    add_report(
        conn,
        2,
        "2026-11-30",
        [
            ("09:00", "09:45", "開発", "API修正"),
        ],
    )

    # 前月と翌月のデータは11月の集計に含めません。
    add_report(
        conn,
        1,
        "2026-10-31",
        [
            ("09:00", "10:00", "調査", "前月の作業"),
        ],
    )
    add_report(
        conn,
        2,
        "2026-12-01",
        [
            ("09:00", "10:00", "会議", "翌月の作業"),
        ],
    )

    conn.commit()
    conn.close()

    return db_path


def test_monthly_summary_groups_by_employee_and_category(monthly_db):
    result = main.get_monthly_summary_data("2026-11")

    assert result["comparison_matched"] is True
    assert result["category_rows"] == [
        {
            "user_id": 1,
            "employee_name": "青木",
            "category": "会議",
            "work_minutes": 60,
        },
        {
            "user_id": 1,
            "employee_name": "青木",
            "category": "開発",
            "work_minutes": 90,
        },
        {
            "user_id": 2,
            "employee_name": "佐藤",
            "category": "開発",
            "work_minutes": 45,
        },
    ]


def test_monthly_summary_totals_by_employee(monthly_db):
    result = main.get_monthly_summary_data("2026-11")

    assert result["employee_rows"] == [
        {
            "user_id": 1,
            "employee_name": "青木",
            "work_minutes": 150,
        },
        {
            "user_id": 2,
            "employee_name": "佐藤",
            "work_minutes": 45,
        },
    ]
    assert result["total_minutes"] == 195


def test_monthly_summary_rejects_invalid_month():
    with pytest.raises(ValueError):
        main.get_monthly_summary_data("2026-13")

    with pytest.raises(ValueError):
        main.get_monthly_summary_data("2026/11")


def test_monthly_summary_excel_has_two_sheets(monthly_db):
    summary = main.get_monthly_summary_data("2026-11")
    output = main.build_monthly_summary_excel("2026-11", summary)
    workbook = load_workbook(output, data_only=True)

    assert workbook.sheetnames == ["社員・分類別", "社員別"]
    assert workbook["社員・分類別"]["A1"].value == (
        "2026-11 月次集計（社員・作業分類別）"
    )
    assert workbook["社員・分類別"]["D7"].value == 195
    assert workbook["社員別"]["C6"].value == 195


def test_monthly_summary_with_no_work_rows(monthly_db):
    result = main.get_monthly_summary_data("2026-09")

    assert result["category_rows"] == []
    assert result["employee_rows"] == []
    assert result["total_minutes"] == 0
