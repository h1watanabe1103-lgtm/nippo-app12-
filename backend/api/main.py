import math
import os
import re
import sqlite3
from contextlib import closing
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pandas as pd

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictFloat,
    StrictInt,
    StrictStr,
    ValidationError,
    field_validator,
    model_validator,
)

DB_PATH = Path(
    os.environ.get(
        "NIPPO_DB_PATH",
        str(Path(__file__).resolve().parents[2] / "nippo.db"),
    )
)
DB_PATH.parent.mkdir(parents=True, exist_ok=True)
TEMPLATE_PATH = Path(__file__).resolve().parents[1] / "templates" / "print-template.xlsx"
MIN_WORK_MINUTES = 8 * 60
MAX_WORK_MINUTES = 20 * 60
TIME_STEP_MINUTES = 15

app = FastAPI(
    title="日報・業務計画書API",
    description="日報・業務計画書の保存、取得、前日分取得、Excel出力を行うAPIです。",
    version="1.3.0",
)

# Next.js（localhost:3000）からFastAPI（localhost:8000）を呼び出せるようにします。
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000", "http://localhost:3001"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)


# ------------------------------------------------------------
# データベース
# ------------------------------------------------------------

def get_connection():
    """SQLiteに接続します。SQLに値を渡す場合は ? を使用します。"""
    # with closing(get_connection()) as conn: と書くと、
    # withの処理が終わったときにDB接続も自動で閉じられます。
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def create_tables():
    """11月版の日報アプリで使用していた6つのテーブルを作成します。"""
    with closing(get_connection()) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS daily_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                target_date TEXT NOT NULL,
                submit_date TEXT,
                reflection TEXT DEFAULT '',
                late_early_out_minutes INTEGER NOT NULL DEFAULT 0,
                early_minutes INTEGER NOT NULL DEFAULT 0,
                overtime_minutes INTEGER NOT NULL DEFAULT 0,
                report_status TEXT NOT NULL DEFAULT 'draft',
                plan_status TEXT NOT NULL DEFAULT 'draft',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                proposal_count INTEGER NOT NULL DEFAULT 0,
                result_check_count INTEGER NOT NULL DEFAULT 0,
                priority_response TEXT NOT NULL DEFAULT '',
                FOREIGN KEY (user_id) REFERENCES users(id),
                UNIQUE (user_id, target_date)
            );

            CREATE TABLE IF NOT EXISTS report_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                daily_report_id INTEGER NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                category TEXT NOT NULL,
                content TEXT NOT NULL,
                is_completed INTEGER NOT NULL DEFAULT 0,
                deliverable TEXT DEFAULT '',
                issue_and_action TEXT DEFAULT '',
                sort_order INTEGER NOT NULL DEFAULT 1,
                FOREIGN KEY (daily_report_id)
                    REFERENCES daily_reports(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS plan_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                daily_report_id INTEGER NOT NULL,
                time_slot INTEGER NOT NULL,
                category TEXT NOT NULL,
                task_name TEXT NOT NULL,
                estimated_minutes INTEGER NOT NULL DEFAULT 15,
                deadline TEXT DEFAULT '',
                remarks TEXT DEFAULT '',
                sort_order INTEGER NOT NULL DEFAULT 1,
                FOREIGN KEY (daily_report_id)
                    REFERENCES daily_reports(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS user_work_categories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id),
                UNIQUE (user_id, name COLLATE NOCASE)
            );

            CREATE TABLE IF NOT EXISTS saved_work_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                category TEXT NOT NULL,
                content TEXT NOT NULL,
                deliverable TEXT NOT NULL DEFAULT '',
                is_completed INTEGER NOT NULL DEFAULT 0,
                issue_and_action TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                UNIQUE (user_id, name COLLATE NOCASE)
            );
            """
        )
        conn.commit()


@app.on_event("startup")
def startup_event():
    create_tables()


# ------------------------------------------------------------
# 時刻の計算
# ------------------------------------------------------------

def time_to_minutes(value: str) -> int:
    """HH:MMの時刻を分に変換します。"""
    # 例：「09:30」を「570分」に変換します。
    if len(value) != 5 or value[2] != ":":
        raise ValueError("時刻はHH:MM形式で入力してください。")

    hour_text = value[:2]
    minute_text = value[3:]

    if not hour_text.isdigit() or not minute_text.isdigit():
        raise ValueError("時刻はHH:MM形式で入力してください。")

    hours = int(hour_text)
    minutes = int(minute_text)

    if hours > 23 or minutes > 59:
        raise ValueError("正しい時刻を入力してください。")

    total_minutes = hours * 60 + minutes
    return total_minutes


def format_minutes(total_minutes: int) -> str:
    """分を「○時間○分」の形にします。"""
    safe_minutes = int(total_minutes)

    if safe_minutes < 0:
        safe_minutes = 0

    hours = safe_minutes // 60
    minutes = safe_minutes % 60

    return f"{hours}時間{minutes:02d}分"


def calculate_summary(
    items: list[Any],
    early_minutes: int,
    overtime_minutes: int,
    late_early_out_minutes: int,
) -> dict[str, int | str]:
    """作業時間、早出・残業、正味時間、アイドル時間を計算します。"""
    work_minutes = 0
    first_start = None
    last_end = None

    # 作業を1件ずつ確認して、時間を合計します。
    for item in items:
        # 入力データとDBから取得したデータの両方に対応します。
        if isinstance(item, dict):
            start_time = item.get("start_time", item.get("startTime", ""))
            end_time = item.get("end_time", item.get("endTime", ""))
        else:
            start_time = item.start_time
            end_time = item.end_time

        start = time_to_minutes(start_time)
        end = time_to_minutes(end_time)

        work_minutes = work_minutes + (end - start)

        if first_start is None or start < first_start:
            first_start = start

        if last_end is None or end > last_end:
            last_end = end

    # 作業がない場合は開始と終了を0分として扱います。
    if first_start is None:
        first_start = 0

    if last_end is None:
        last_end = 0

    early_total = int(early_minutes)
    overtime_total = int(overtime_minutes)
    late_early_out_total = int(late_early_out_minutes)

    if early_total < 0:
        early_total = 0

    if overtime_total < 0:
        overtime_total = 0

    idle_minutes = last_end - first_start - work_minutes
    if idle_minutes < 0:
        idle_minutes = 0

    net_work_minutes = work_minutes - late_early_out_total
    if net_work_minutes < 0:
        net_work_minutes = 0

    early_overtime = early_total + overtime_total

    summary = {
        "workMinutes": work_minutes,
        "workTime": format_minutes(work_minutes),
        "earlyMinutes": early_total,
        "overtimeMinutes": overtime_total,
        "earlyOvertimeMinutes": early_overtime,
        "netWorkMinutes": net_work_minutes,
        "idleMinutes": idle_minutes,
        "earlyOvertimeTime": format_minutes(early_overtime),
        "netWorkTime": format_minutes(net_work_minutes),
        "idleTime": format_minutes(idle_minutes),
    }

    return summary


def to_camel_case(name: str) -> str:
    """Pythonの名前をNext.jsで使う名前に変換します。"""
    words = name.split("_")
    new_name = words[0]

    # 例：「user_id」を「userId」にします。
    for word in words[1:]:
        new_name = new_name + word.capitalize()

    return new_name


class ApiModel(BaseModel):
    # Next.js側のcamelCaseとPython側のsnake_caseの両方を受け付けます。
    model_config = ConfigDict(
        alias_generator=to_camel_case,
        populate_by_name=True,
    )


# ------------------------------------------------------------
# 入力データのチェック（Pydantic）
# ------------------------------------------------------------

class UserCreate(ApiModel):
    name: str = Field(min_length=1, max_length=50)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("社員名を入力してください。")
        return value


class WorkItemCreate(ApiModel):
    start_time: str
    end_time: str
    category: str = Field(min_length=1, max_length=30)
    content: str = ""
    is_completed: bool = False
    deliverable: str = ""
    issue_and_action: str = ""

    @field_validator("start_time", "end_time")
    @classmethod
    def validate_time(cls, value: str) -> str:
        # まず、時刻が「HH:MM」の形になっているか確認します。
        if len(value) != 5 or value[2] != ":":
            raise ValueError("開始時刻と終了時刻はHH:MM形式で入力してください。")

        hour_text = value[:2]
        minute_text = value[3:]

        if not hour_text.isdigit() or not minute_text.isdigit():
            raise ValueError("開始時刻と終了時刻はHH:MM形式で入力してください。")

        hours = int(hour_text)
        minutes = int(minute_text)

        if hours > 23 or minutes > 59:
            raise ValueError("正しい時刻を入力してください。")

        total_minutes = hours * 60 + minutes

        if total_minutes < MIN_WORK_MINUTES or total_minutes > MAX_WORK_MINUTES:
            raise ValueError("時刻は8:00〜20:00の範囲で入力してください。")

        if total_minutes % TIME_STEP_MINUTES != 0:
            raise ValueError("時刻は15分単位で入力してください。")

        return value


    @field_validator("category")
    @classmethod
    def validate_category(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("作業分類を入力してください。")
        return value

    @model_validator(mode="after")
    def validate_start_end(self):
        start = time_to_minutes(self.start_time)
        end = time_to_minutes(self.end_time)
        if start >= end:
            raise ValueError("開始時刻は終了時刻より前にしてください。")
        return self


class DailyReportCreate(ApiModel):
    user_id: int = Field(gt=0)
    target_date: date
    reflection: str = ""
    early_minutes: int = Field(default=0, ge=0)
    overtime_minutes: int = Field(default=0, ge=0)
    late_early_out_minutes: int = Field(default=0, ge=0)
    items: list[WorkItemCreate] = Field(min_length=1, max_length=64)
    create_only: bool = False

    @field_validator("early_minutes", "overtime_minutes", "late_early_out_minutes")
    @classmethod
    def validate_quarter_hour(cls, value: int) -> int:
        if value % TIME_STEP_MINUTES != 0:
            raise ValueError("時間は15分単位で入力してください。")
        return value

    @model_validator(mode="after")
    def validate_no_overlap(self):
        # 作業行を2件ずつ比べて、時間が重なっていないか確認します。
        for first_index in range(len(self.items)):
            first_item = self.items[first_index]
            first_start = time_to_minutes(first_item.start_time)
            first_end = time_to_minutes(first_item.end_time)

            for second_index in range(first_index + 1, len(self.items)):
                second_item = self.items[second_index]
                second_start = time_to_minutes(second_item.start_time)
                second_end = time_to_minutes(second_item.end_time)

                # 2つの作業時間が重なっているかを確認します。
                if first_start < second_end and second_start < first_end:
                    first_line = first_index + 1
                    second_line = second_index + 1
                    raise ValueError(
                        f"{first_line}行目と{second_line}行目の作業時間が重なっています。"
                    )

        return self



# ------------------------------------------------------------
# 業務計画書の入力チェック
# ------------------------------------------------------------

PLAN_TIME_BANDS = (1, 2, 3)
PLAN_CATEGORIES = {
    "開発",
    "設計",
    "調査",
    "会議",
    "レビュー",
    "問い合わせ対応",
    "その他",
}


class PlanTaskInput(ApiModel):
    id: StrictStr
    category: StrictStr
    task_name: StrictStr
    estimated_minutes: StrictInt | StrictFloat | None
    deadline: StrictStr
    remarks: StrictStr


class BusinessPlanInput(ApiModel):
    target_date: StrictStr
    user_id: StrictInt | StrictFloat
    proposal_count: StrictInt | StrictFloat
    result_check_count: StrictInt | StrictFloat
    priority_response: StrictStr
    slots: dict[str, list[PlanTaskInput]]


def is_integer_number(value: int | float) -> bool:
    """小数ではなく整数として使える数か確認します。"""
    if isinstance(value, bool):
        return False

    if isinstance(value, int):
        return True

    if isinstance(value, float):
        if math.isfinite(value) and value.is_integer():
            return True

    return False


def validate_business_plan(value: BusinessPlanInput) -> list[str]:
    """業務計画書に入力された内容を確認します。"""
    errors = []

    # 提出日が正しい日付か確認します。
    date_format = re.fullmatch(r"\d{4}-\d{2}-\d{2}", value.target_date)

    if date_format is None:
        errors.append("提出日を正しく入力してください。")
    else:
        try:
            check_date = date.fromisoformat(value.target_date)

            if check_date.isoformat() != value.target_date:
                errors.append("提出日が正しい日付ではありません。")
        except ValueError:
            errors.append("提出日が正しい日付ではありません。")

    # 社員ID、件数、優先対応の入力を確認します。
    if not is_integer_number(value.user_id):
        errors.append("氏名を選択してください。")
    elif value.user_id <= 0:
        errors.append("氏名を選択してください。")

    if not is_integer_number(value.proposal_count):
        errors.append("提案数は0以上の整数で入力してください。")
    elif value.proposal_count < 0:
        errors.append("提案数は0以上の整数で入力してください。")

    if not is_integer_number(value.result_check_count):
        errors.append("結果確認数は0以上の整数で入力してください。")
    elif value.result_check_count < 0:
        errors.append("結果確認数は0以上の整数で入力してください。")

    if len(value.priority_response) > 1000:
        errors.append("優先対応は1000文字以内で入力してください。")

    # 3つの時間帯を順番に確認します。
    band_labels = {
        1: "午前",
        2: "午後（前半）",
        3: "午後（後半）",
    }

    for band_id in PLAN_TIME_BANDS:
        band_key = str(band_id)
        rows = value.slots.get(band_key)
        label = band_labels[band_id]

        if rows is None:
            errors.append(f"{label}の入力内容が正しくありません。")
            continue

        if len(rows) > 6:
            errors.append(f"{label}は6行まで入力できます。")

        # その行に何か入力されているか調べます。
        for index, row in enumerate(rows, start=1):
            has_any_value = False

            if row.category != "":
                has_any_value = True

            if row.task_name.strip() != "":
                has_any_value = True

            if row.deadline.strip() != "":
                has_any_value = True

            if row.remarks.strip() != "":
                has_any_value = True

            if row.estimated_minutes is not None:
                has_any_value = True

            # 何も入力されていない行はチェックを飛ばします。
            if not has_any_value:
                continue

            prefix = f"{label} {index}行目："

            if row.category not in PLAN_CATEGORIES:
                errors.append(prefix + "作業分類を選択してください。")

            if row.task_name.strip() == "":
                errors.append(prefix + "作業名を入力してください。")

            if len(row.task_name) > 200:
                errors.append(prefix + "作業名は200文字以内で入力してください。")

            if row.estimated_minutes is None:
                errors.append(prefix + "所要時間は0以上の分数で入力してください。")
            elif not is_integer_number(row.estimated_minutes):
                errors.append(prefix + "所要時間は0以上の分数で入力してください。")
            elif row.estimated_minutes < 0:
                errors.append(prefix + "所要時間は0以上の分数で入力してください。")

            if len(row.deadline) > 100:
                errors.append(prefix + "納期は100文字以内で入力してください。")

            if len(row.remarks) > 1000:
                errors.append(prefix + "備考は1000文字以内で入力してください。")

    return errors



def _nth_japanese_weekday(year: int, month: int, js_weekday: int, occurrence: int) -> date:
    """月内の第N曜日を返します。js_weekdayは日曜=0、月曜=1です。"""
    first_day = date(year, month, 1)
    python_weekday = (js_weekday + 6) % 7
    offset = (python_weekday - first_day.weekday()) % 7
    day = 1 + offset + (occurrence - 1) * 7
    return date(year, month, day)


def _japanese_equinox_day(year: int, spring: bool) -> int:
    """旧Next.js版と同じ近似式で春分・秋分の日を算出します。"""
    if spring:
        base = 20.8431
    else:
        base = 23.2488
    elapsed = year - 1980
    return math.floor(base + 0.242194 * elapsed - math.floor(elapsed / 4))


def _japanese_holidays(year: int) -> set[date]:
    """旧Next.js版の祝日・国民の休日・振替休日の計算を移植しています。"""
    fixed_holidays = {
        date(year, 1, 1),
        _nth_japanese_weekday(year, 1, 1, 2),
        date(year, 2, 11),
        date(year, 2, 23),
        date(year, 3, _japanese_equinox_day(year, True)),
        date(year, 4, 29),
        date(year, 5, 3),
        date(year, 5, 4),
        date(year, 5, 5),
        _nth_japanese_weekday(year, 7, 1, 3),
        date(year, 8, 11),
        _nth_japanese_weekday(year, 9, 1, 3),
        date(year, 9, _japanese_equinox_day(year, False)),
        _nth_japanese_weekday(year, 10, 1, 2),
        date(year, 11, 3),
        date(year, 11, 23),
    }

    citizen_holidays: set[date] = set()
    current = date(year, 1, 1)
    while current.year == year:
        previous = current - timedelta(days=1)
        following = current + timedelta(days=1)
        if (
            current not in fixed_holidays
            and previous in fixed_holidays
            and following in fixed_holidays
        ):
            citizen_holidays.add(current)
        current += timedelta(days=1)

    substitute_holidays: set[date] = set()
    for holiday in fixed_holidays:
        if holiday.weekday() != 6:
            continue
        candidate = holiday + timedelta(days=1)
        while (
            candidate in fixed_holidays
            or candidate in citizen_holidays
            or candidate in substitute_holidays
        ):
            candidate += timedelta(days=1)
        if candidate.year == year:
            substitute_holidays.add(candidate)

    return fixed_holidays | citizen_holidays | substitute_holidays


def get_next_japanese_business_day(target: date) -> date:
    """指定日の翌日から、土日・日本の祝日を除いた最初の日を返します。"""
    candidate = target + timedelta(days=1)
    while candidate.weekday() >= 5 or candidate in _japanese_holidays(candidate.year):
        candidate += timedelta(days=1)
    return candidate


def minutes_to_label(minutes: int) -> str:
    """分を「○時間○分」の形にします。"""
    safe_minutes = int(minutes)

    if safe_minutes < 0:
        safe_minutes = 0

    hours = safe_minutes // 60
    rest = safe_minutes % 60

    if hours == 0:
        return f"{rest}分"

    if rest == 0:
        return f"{hours}時間"

    return f"{hours}時間{rest}分"



def build_business_plan_excel(plan: BusinessPlanInput, user_name: str) -> BytesIO:
    """既存Excel雛形を開き、業務計画書シートの値だけを差し替えます。"""
    if not TEMPLATE_PATH.is_file():
        raise FileNotFoundError(f"Excel雛形が見つかりません: {TEMPLATE_PATH}")

    workbook = load_workbook(TEMPLATE_PATH)
    try:
        if "業務計画書" in workbook.sheetnames:
            sheet = workbook["業務計画書"]
        elif len(workbook.worksheets) >= 2:
            # 旧テンプレートは1枚目が日報、2枚目が業務計画書です。
            sheet = workbook.worksheets[1]
        else:
            raise ValueError("テンプレートに業務計画書シートがありません。")

        target_date = date.fromisoformat(plan.target_date)
        planned_date = get_next_japanese_business_day(target_date)

        # 見出し・日付など、旧Next.js版と同じ固定セルへ値を設定します。
        sheet["G3"] = f"：　{target_date.year}年　{target_date.month}月　{target_date.day}日"
        sheet["G4"] = user_name
        sheet["B5"] = f"{planned_date.month}月  {planned_date.day}日に行なう業務です"

        total_minutes = 0

        # Excelの各時間帯で、入力できる6行を順番に確認します。
        section_rows = {
            1: 7,
            2: 14,
            3: 21,
        }

        for band_id in (1, 2, 3):
            tasks = plan.slots[str(band_id)]

            for index in range(6):
                row_number = section_rows[band_id] + index

                # 入力された作業があるか確認します。
                task = None
                if index < len(tasks):
                    task = tasks[index]

                if task is None:
                    sheet[f"B{row_number}"] = None
                    sheet[f"C{row_number}"] = None
                    sheet[f"D{row_number}"] = None
                    sheet[f"F{row_number}"] = None
                    sheet[f"G{row_number}"] = None
                else:
                    sheet[f"B{row_number}"] = task.category
                    sheet[f"C{row_number}"] = task.task_name.strip()

                    if task.estimated_minutes is None:
                        sheet[f"D{row_number}"] = None
                    else:
                        minutes_label = minutes_to_label(int(task.estimated_minutes))
                        sheet[f"D{row_number}"] = minutes_label

                    sheet[f"F{row_number}"] = task.deadline.strip()
                    sheet[f"G{row_number}"] = task.remarks.strip()

                    if task.estimated_minutes is not None:
                        total_minutes = total_minutes + int(task.estimated_minutes)

                # 予工数（E列）と完了有無（H列）は空欄にします。
                # セルの書式はテンプレートに残します。
                sheet[f"E{row_number}"] = None
                sheet[f"H{row_number}"] = None

        # 予定時間の合計を設定します。
        sheet["D28"] = minutes_to_label(total_minutes)

        output = BytesIO()
        workbook.save(output)
        output.seek(0)
        return output
    finally:
        workbook.close()



# ------------------------------------------------------------
# データベースの内容を画面用データに変換
# ------------------------------------------------------------

def item_to_api(row: sqlite3.Row) -> dict[str, Any]:
    """DBの作業行をNext.js画面でも利用しやすいcamelCaseに変換します。"""
    return {
        "id": str(row["id"]),
        "startTime": row["start_time"],
        "endTime": row["end_time"],
        "category": row["category"],
        "content": row["content"],
        "deliverable": row["deliverable"] or "",
        "isCompleted": bool(row["is_completed"]),
        "issueAndAction": row["issue_and_action"] or "",
    }


def load_report(conn: sqlite3.Connection, report_row: sqlite3.Row) -> dict[str, Any]:
    """日報1件と、その日報に登録されている作業を取得します。"""
    report_id = int(report_row["id"])

    item_rows = conn.execute(
        "SELECT * FROM report_items WHERE daily_report_id = ? ORDER BY sort_order, id",
        (report_id,),
    ).fetchall()

    # 作業データを1件ずつ画面用の形に変換します。
    items = []
    for row in item_rows:
        item = item_to_api(row)
        items.append(item)

    summary = calculate_summary(
        items,
        int(report_row["early_minutes"] or 0),
        int(report_row["overtime_minutes"] or 0),
        int(report_row["late_early_out_minutes"] or 0),
    )

    report = {
        "reportId": report_id,
        "targetDate": report_row["target_date"],
        "userId": int(report_row["user_id"]),
        "reflection": report_row["reflection"] or "",
        "earlyMinutes": int(report_row["early_minutes"] or 0),
        "overtimeMinutes": int(report_row["overtime_minutes"] or 0),
        "lateEarlyOutMinutes": int(report_row["late_early_out_minutes"] or 0),
        "items": items,
        "summary": summary,
    }

    return report




def load_business_plan(
    conn: sqlite3.Connection,
    user_id: int,
    target_date: str,
) -> dict[str, Any] | None:
    """指定した社員と日付の業務計画書を取得します。"""
    plan_row = conn.execute(
        """
        SELECT id, target_date, plan_status, proposal_count,
               result_check_count, priority_response
        FROM daily_reports
        WHERE user_id = ? AND target_date = ?
        """,
        (user_id, target_date),
    ).fetchone()

    if plan_row is None:
        return None

    if plan_row["plan_status"] != "saved":
        return None

    # 時間帯ごとの作業を入れるための空のリストを用意します。
    slots = {
        "1": [],
        "2": [],
        "3": [],
    }

    item_rows = conn.execute(
        """
        SELECT id, time_slot, category, task_name, estimated_minutes, deadline, remarks
        FROM plan_items
        WHERE daily_report_id = ?
        ORDER BY time_slot, sort_order, id
        """,
        (int(plan_row["id"]),),
    ).fetchall()

    for row in item_rows:
        band_id = int(row["time_slot"])

        if band_id not in PLAN_TIME_BANDS:
            continue

        task = {
            "id": str(row["id"]),
            "category": str(row["category"]),
            "taskName": str(row["task_name"]),
            "estimatedMinutes": int(row["estimated_minutes"] or 0),
            "deadline": str(row["deadline"] or ""),
            "remarks": str(row["remarks"] or ""),
        }

        slots[str(band_id)].append(task)

    plan = {
        "reportId": int(plan_row["id"]),
        "targetDate": str(plan_row["target_date"]),
        "proposalCount": int(plan_row["proposal_count"] or 0),
        "resultCheckCount": int(plan_row["result_check_count"] or 0),
        "priorityResponse": str(plan_row["priority_response"] or ""),
        "slots": slots,
    }

    return plan



# ------------------------------------------------------------
# 日報API
# ------------------------------------------------------------

@app.post("/users", status_code=201, tags=["社員"])
def create_user(user: UserCreate):
    """空のDBから試せるように社員を登録します。"""
    with closing(get_connection()) as conn:
        try:
            cursor = conn.execute("INSERT INTO users (name) VALUES (?)", (user.name,))
            conn.commit()
            return {"id": cursor.lastrowid, "name": user.name, "user": {"id": cursor.lastrowid, "name": user.name}}
        except sqlite3.IntegrityError as error:
            conn.rollback()
            raise HTTPException(status_code=400, detail="社員を登録できませんでした。") from error


@app.post("/reports", status_code=201, tags=["日報"])
def create_report(report: DailyReportCreate, response: Response):
    """日報と作業内容を保存します。同じ社員・日付は更新できます。"""
    with closing(get_connection()) as conn:
        try:
            user = conn.execute(
                "SELECT id FROM users WHERE id = ?",
                (report.user_id,),
            ).fetchone()
            if user is None:
                raise HTTPException(
                    status_code=404,
                    detail="社員が見つかりません。先に社員を登録してください。",
                )

            existing = conn.execute(
                "SELECT id FROM daily_reports WHERE user_id = ? AND target_date = ?",
                (report.user_id, report.target_date.isoformat()),
            ).fetchone()
            if existing and report.create_only:
                raise HTTPException(
                    status_code=409,
                    detail="この日付には既存の日報があります。別の日付を選択してください。",
                )

            if existing:
                report_id = int(existing["id"])
                conn.execute(
                    """
                    UPDATE daily_reports
                    SET reflection = ?, early_minutes = ?, overtime_minutes = ?,
                        late_early_out_minutes = ?, report_status = 'saved',
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                    """,
                    (
                        report.reflection,
                        report.early_minutes,
                        report.overtime_minutes,
                        report.late_early_out_minutes,
                        report_id,
                    ),
                )
                conn.execute(
                    "DELETE FROM report_items WHERE daily_report_id = ?",
                    (report_id,),
                )
                mode = "updated"
            else:
                cursor = conn.execute(
                    """
                    INSERT INTO daily_reports (
                        user_id, target_date, reflection, early_minutes,
                        overtime_minutes, late_early_out_minutes, report_status, plan_status
                    )
                    VALUES (?, ?, ?, ?, ?, ?, 'saved', 'draft')
                    """,
                    (
                        report.user_id,
                        report.target_date.isoformat(),
                        report.reflection,
                        report.early_minutes,
                        report.overtime_minutes,
                        report.late_early_out_minutes,
                    ),
                )
                report_id = int(cursor.lastrowid)
                mode = "created"

            for index, item in enumerate(report.items, start=1):
                conn.execute(
                    """
                    INSERT INTO report_items (
                        daily_report_id, start_time, end_time, category, content,
                        is_completed, deliverable, issue_and_action, sort_order
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        report_id,
                        item.start_time,
                        item.end_time,
                        item.category,
                        item.content,
                        int(item.is_completed),
                        item.deliverable,
                        item.issue_and_action,
                        index,
                    ),
                )

            conn.commit()
            summary = calculate_summary(
                report.items,
                report.early_minutes,
                report.overtime_minutes,
                report.late_early_out_minutes,
            )
            if mode == "updated":
                response.status_code = 200

            if mode == "updated":
                message = "既存の日報を更新しました。"
            else:
                message = "日報を保存しました。"

            return {
                "message": message,
                "reportId": report_id,
                "mode": mode,
                "summary": summary,
            }
        except HTTPException:
            conn.rollback()
            raise
        except sqlite3.IntegrityError as error:
            conn.rollback()
            raise HTTPException(
                status_code=409,
                detail="同じ社員・日付の日報を保存できませんでした。",
            ) from error


@app.get("/reports/{report_id}", tags=["日報"])
def get_report(report_id: int):
    """日報IDを指定して、日報と作業内容を1件取得します。"""
    with closing(get_connection()) as conn:
        report_row = conn.execute(
            "SELECT * FROM daily_reports WHERE id = ?",
            (report_id,),
        ).fetchone()
        if report_row is None:
            raise HTTPException(status_code=404, detail="日報が見つかりません。")
        return {"report": load_report(conn, report_row)}


@app.get("/reports", tags=["日報"])
def list_reports(
    target_date: date | None = Query(default=None, alias="targetDate"),
    user_id: int | None = Query(default=None, alias="userId", gt=0),
):
    """日報一覧を取得します。日付・社員IDの両方を指定すると対象日報を1件取得します。"""
    with closing(get_connection()) as conn:
        # Next.jsの日報フォームからの既存の取得呼び出しにも合わせます。
        if target_date is not None and user_id is not None:
            report_row = conn.execute(
                "SELECT * FROM daily_reports WHERE user_id = ? AND target_date = ?",
                (user_id, target_date.isoformat()),
            ).fetchone()
            if report_row is None:
                return {"report": None}
            return {"report": load_report(conn, report_row)}

        date_value = None
        if target_date is not None:
            date_value = target_date.isoformat()

        rows = conn.execute(
            """
            SELECT
                dr.id,
                dr.user_id,
                u.name AS user_name,
                dr.target_date,
                dr.reflection,
                dr.report_status,
                dr.plan_status,
                dr.late_early_out_minutes,
                dr.early_minutes,
                dr.overtime_minutes,
                COUNT(ri.id) AS item_count
            FROM daily_reports AS dr
            INNER JOIN users AS u ON u.id = dr.user_id
            LEFT JOIN report_items AS ri ON ri.daily_report_id = dr.id
            WHERE (? IS NULL OR dr.target_date = ?)
              AND (? IS NULL OR dr.user_id = ?)
            GROUP BY dr.id
            ORDER BY dr.target_date DESC, dr.id DESC
            """,
            (date_value, date_value, user_id, user_id),
        ).fetchall()
        reports = []

        for row in rows:
            report = dict(row)
            reports.append(report)

        return {"reports": reports}




# ------------------------------------------------------------
# 業務計画書API
# ------------------------------------------------------------

@app.get("/plans", tags=["業務計画書"])
def get_business_plan(
    target_date: str | None = Query(default=None, alias="date"),
    user_id: str | None = Query(default=None, alias="userId"),
    source: str = Query(default="current"),
):
    """業務計画書を取得します。source=previousでカレンダー上の前日分を返します。"""
    if (
        target_date is None
        or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", target_date)
        or user_id is None
        or not re.fullmatch(r"\d+", user_id)
    ):
        return JSONResponse(
            {"error": "提出日と氏名を指定してください。"},
            status_code=400,
        )

    try:
        parsed_date = date.fromisoformat(target_date)
        numeric_user_id = int(user_id)
        if parsed_date.isoformat() != target_date or numeric_user_id <= 0:
            raise ValueError("invalid date or user")
    except ValueError:
        return JSONResponse(
            {"error": "提出日と氏名を指定してください。"},
            status_code=400,
        )

    is_previous = False
    if source == "previous":
        is_previous = True

    if is_previous:
        previous_date = parsed_date - timedelta(days=1)
        lookup_date = previous_date.isoformat()
    else:
        lookup_date = parsed_date.isoformat()


    try:
        with closing(get_connection()) as conn:
            plan = load_business_plan(conn, numeric_user_id, lookup_date)
        return {
            "plan": plan,
            "sourceDate": lookup_date,
            "targetDate": target_date,
            "isPrevious": is_previous,
        }
    except sqlite3.Error:
        return JSONResponse(
            {"error": "業務計画を取得できませんでした。"},
            status_code=500,
        )


@app.post("/plans", status_code=201, tags=["業務計画書"])
async def save_business_plan(request: Request):
    """業務計画書を保存します。日報本体がある場合は内容を残して計画だけ更新します。"""
    try:
        body = await request.json()
    except Exception:
        return JSONResponse(
            {"error": "送信データを読み取れませんでした。"},
            status_code=400,
        )

    try:
        plan = BusinessPlanInput.model_validate(body)
    except ValidationError:
        return JSONResponse(
            {"error": "入力データの形式が正しくありません。"},
            status_code=400,
        )

    errors = validate_business_plan(plan)
    if errors:
        return JSONResponse({"errors": errors}, status_code=400)

    target_date = date.fromisoformat(plan.target_date).isoformat()

    with closing(get_connection()) as conn:
        user = conn.execute(
            "SELECT id FROM users WHERE id = ?",
            (int(plan.user_id),),
        ).fetchone()
        if user is None:
            return JSONResponse(
                {"error": "選択された社員が見つかりません。"},
                status_code=400,
            )

        try:
            conn.execute("BEGIN TRANSACTION")
            existing = conn.execute(
                """
                SELECT id FROM daily_reports
                WHERE user_id = ? AND target_date = ?
                """,
                (int(plan.user_id), target_date),
            ).fetchone()

            if existing:
                report_id = int(existing["id"])
                # 日報本文は残し、KPIと業務計画書だけを更新します。
                conn.execute(
                    """
                    UPDATE daily_reports
                    SET proposal_count = ?, result_check_count = ?,
                        priority_response = ?, plan_status = 'saved',
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                    """,
                    (
                        int(plan.proposal_count),
                        int(plan.result_check_count),
                        plan.priority_response,
                        report_id,
                    ),
                )
            else:
                cursor = conn.execute(
                    """
                    INSERT INTO daily_reports (
                        user_id, target_date, reflection, late_early_out_minutes,
                        report_status, plan_status, proposal_count,
                        result_check_count, priority_response
                    )
                    VALUES (?, ?, '', 0, 'draft', 'saved', ?, ?, ?)
                    """,
                    (
                        int(plan.user_id),
                        target_date,
                        int(plan.proposal_count),
                        int(plan.result_check_count),
                        plan.priority_response,
                    ),
                )
                report_id = int(cursor.lastrowid)

            if report_id <= 0:
                raise RuntimeError("日報IDを取得できませんでした。")

            conn.execute(
                "DELETE FROM plan_items WHERE daily_report_id = ?",
                (report_id,),
            )

            for band_id in PLAN_TIME_BANDS:
                tasks = plan.slots[str(band_id)]
                for index, task in enumerate(tasks, start=1):
                    # 完全な空行は保存しません。
                    if (
                        not task.category
                        and not task.task_name.strip()
                        and task.estimated_minutes is None
                        and not task.deadline.strip()
                        and not task.remarks.strip()
                    ):
                        continue

                    conn.execute(
                        """
                        INSERT INTO plan_items (
                            daily_report_id, time_slot, category, task_name,
                            estimated_minutes, deadline, remarks, sort_order
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            report_id,
                            band_id,
                            task.category,
                            task.task_name.strip(),
                            int(task.estimated_minutes or 0),
                            task.deadline.strip(),
                            task.remarks.strip(),
                            index,
                        ),
                    )

            conn.commit()
            return JSONResponse(
                {"message": "業務計画を保存しました。", "reportId": report_id},
                status_code=201,
            )
        except Exception:
            conn.rollback()
            return JSONResponse(
                {"error": "業務計画の保存に失敗しました。"},
                status_code=500,
            )



@app.post("/plans/export", tags=["業務計画書"])
async def export_business_plan(request: Request):
    """雛形へ業務計画書の値を反映し、Excelファイルを返します。"""
    try:
        body = await request.json()
    except Exception:
        return JSONResponse(
            {"error": "送信データを読み取れませんでした。"},
            status_code=400,
        )

    try:
        plan = BusinessPlanInput.model_validate(body)
    except ValidationError:
        return JSONResponse(
            {"error": "業務計画データの形式が正しくありません。"},
            status_code=400,
        )

    errors = validate_business_plan(plan)
    if errors:
        return JSONResponse({"errors": errors}, status_code=400)

    try:
        with closing(get_connection()) as conn:
            user = conn.execute(
                "SELECT name FROM users WHERE id = ?",
                (int(plan.user_id),),
            ).fetchone()

        if user is None:
            return JSONResponse(
                {"error": "選択された社員が見つかりません。"},
                status_code=404,
            )

        user_name = str(user["name"])
        output = build_business_plan_excel(plan, user_name)
        date_code = plan.target_date[5:7] + plan.target_date[8:10]
        # ファイル名に使えない記号を取り除きます。
        invalid_characters = '<>:"/\\|?*'
        safe_user_name = ""

        for character in user_name:
            if character not in invalid_characters:
                safe_user_name = safe_user_name + character

        # ファイル名に不要な空白を取り除きます。
        safe_user_name = "".join(safe_user_name.split())
        filename = f"{date_code}業務計画書{safe_user_name}.xlsx"

        return StreamingResponse(
            output,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}",
                "Cache-Control": "no-store",
            },
        )
    except FileNotFoundError:
        return JSONResponse(
            {"error": "Excel雛形が見つかりません。backend/templates/print-template.xlsxを確認してください。"},
            status_code=500,
        )
    except Exception:
        return JSONResponse(
            {"error": "業務計画書Excelの作成に失敗しました。"},
            status_code=500,
        )


# ------------------------------------------------------------
# 月次集計
# ------------------------------------------------------------

def get_month_date_range(month: str) -> tuple[str, str]:
    """YYYY-MMから、集計開始日と翌月の開始日を返します。"""
    if not re.fullmatch(r"\d{4}-\d{2}", month):
        raise ValueError("対象月はYYYY-MM形式で指定してください。")

    try:
        first_day = date.fromisoformat(month + "-01")
    except ValueError:
        raise ValueError("存在する年月を指定してください。")

    if first_day.month == 12:
        next_month = date(first_day.year + 1, 1, 1)
    else:
        next_month = date(first_day.year, first_day.month + 1, 1)

    return first_day.isoformat(), next_month.isoformat()


def get_monthly_summary_data(month: str) -> dict[str, Any]:
    """
    指定月の作業明細を取得し、pandasとSQLの集計結果を照合します。

    集計対象はreport_itemsの作業行です。
    作業時間は終了時刻から開始時刻を引いた分数です。
    """
    start_date, end_date = get_month_date_range(month)

    with closing(get_connection()) as conn:
        # 1. SQLで月内の作業明細を1行ずつ取得します。
        work_rows = conn.execute(
            """
            SELECT
                u.id AS user_id,
                u.name AS employee_name,
                ri.category AS category,
                ri.start_time AS start_time,
                ri.end_time AS end_time
            FROM daily_reports AS dr
            INNER JOIN users AS u ON u.id = dr.user_id
            INNER JOIN report_items AS ri ON ri.daily_report_id = dr.id
            WHERE dr.target_date >= ?
              AND dr.target_date < ?
            ORDER BY u.id, ri.category, dr.target_date, ri.start_time, ri.id
            """,
            (start_date, end_date),
        ).fetchall()

        # 2. 取得した作業明細をpandasの表にします。
        columns = [
            "user_id",
            "employee_name",
            "category",
            "start_time",
            "end_time",
        ]
        work_data = []

        for row in work_rows:
            work_data.append(dict(row))

        work_frame = pd.DataFrame(work_data, columns=columns)

        # 3. pandasで開始時刻と終了時刻を分に変換します。
        if len(work_frame) > 0:
            start_times = pd.to_datetime(
                work_frame["start_time"],
                format="%H:%M",
            )
            end_times = pd.to_datetime(
                work_frame["end_time"],
                format="%H:%M",
            )

            work_frame["work_minutes"] = (
                (end_times - start_times).dt.total_seconds() / 60
            ).astype(int)

            # 4. 社員別・作業分類別に作業時間を合計します。
            pandas_result = (
                work_frame.groupby(
                    ["user_id", "employee_name", "category"],
                    as_index=False,
                    sort=True,
                )["work_minutes"]
                .sum()
            )
            pandas_result = pandas_result.sort_values(
                ["user_id", "category"]
            ).reset_index(drop=True)
        else:
            pandas_result = pd.DataFrame(
                columns=[
                    "user_id",
                    "employee_name",
                    "category",
                    "work_minutes",
                ]
            )

        # 5. 同じ集計をSQLのSUM・GROUP BYでも実行します。
        sql_rows = conn.execute(
            """
            SELECT
                u.id AS user_id,
                u.name AS employee_name,
                ri.category AS category,
                SUM(
                    (
                        CAST(SUBSTR(ri.end_time, 1, 2) AS INTEGER) * 60
                        + CAST(SUBSTR(ri.end_time, 4, 2) AS INTEGER)
                    )
                    -
                    (
                        CAST(SUBSTR(ri.start_time, 1, 2) AS INTEGER) * 60
                        + CAST(SUBSTR(ri.start_time, 4, 2) AS INTEGER)
                    )
                ) AS work_minutes
            FROM daily_reports AS dr
            INNER JOIN users AS u ON u.id = dr.user_id
            INNER JOIN report_items AS ri ON ri.daily_report_id = dr.id
            WHERE dr.target_date >= ?
              AND dr.target_date < ?
            GROUP BY u.id, u.name, ri.category
            ORDER BY u.id, ri.category
            """,
            (start_date, end_date),
        ).fetchall()

        # 6. pandasとSQLの値を同じ形にして比較します。
        pandas_values = []

        for row in pandas_result.itertuples(index=False, name=None):
            pandas_values.append(
                (
                    int(row[0]),
                    str(row[1]),
                    str(row[2]),
                    int(row[3]),
                )
            )

        sql_values = []

        for row in sql_rows:
            sql_values.append(
                (
                    int(row["user_id"]),
                    str(row["employee_name"]),
                    str(row["category"]),
                    int(row["work_minutes"]),
                )
            )

        if pandas_values != sql_values:
            raise RuntimeError("pandasとSQLの月次集計結果が一致しません。")

    # 7. 社員別の合計もpandasで計算します。
    if len(pandas_result) > 0:
        employee_frame = (
            pandas_result.groupby(
                ["user_id", "employee_name"],
                as_index=False,
                sort=True,
            )["work_minutes"]
            .sum()
        )
    else:
        employee_frame = pd.DataFrame(
            columns=["user_id", "employee_name", "work_minutes"]
        )

    category_rows = []

    for row in pandas_result.itertuples(index=False, name=None):
        category_rows.append(
            {
                "user_id": int(row[0]),
                "employee_name": str(row[1]),
                "category": str(row[2]),
                "work_minutes": int(row[3]),
            }
        )

    employee_rows = []

    for row in employee_frame.itertuples(index=False, name=None):
        employee_rows.append(
            {
                "user_id": int(row[0]),
                "employee_name": str(row[1]),
                "work_minutes": int(row[2]),
            }
        )

    total_minutes = 0

    for row in category_rows:
        total_minutes = total_minutes + row["work_minutes"]

    return {
        "month": month,
        "category_rows": category_rows,
        "employee_rows": employee_rows,
        "total_minutes": total_minutes,
        "comparison_matched": True,
    }


def build_monthly_summary_excel(month: str, summary: dict[str, Any]) -> BytesIO:
    """月次集計を2シートのExcelファイルにします。"""
    workbook = Workbook()

    # 1枚目：社員・作業分類別の集計
    category_sheet = workbook.active
    category_sheet.title = "社員・分類別"
    category_sheet["A1"] = f"{month} 月次集計（社員・作業分類別）"
    category_sheet.merge_cells("A1:D1")
    category_sheet.append([])
    category_sheet.append(
        ["社員名", "作業分類", "合計作業時間", "合計分"]
    )

    for row in summary["category_rows"]:
        category_sheet.append(
            [
                row["employee_name"],
                row["category"],
                format_minutes(row["work_minutes"]),
                row["work_minutes"],
            ]
        )

    category_data_end = category_sheet.max_row
    category_sheet.append(
        [
            "全社員合計",
            "",
            format_minutes(summary["total_minutes"]),
            summary["total_minutes"],
        ]
    )

    # 2枚目：社員ごとの合計
    employee_sheet = workbook.create_sheet("社員別")
    employee_sheet["A1"] = f"{month} 月次集計（社員別）"
    employee_sheet.merge_cells("A1:C1")
    employee_sheet.append([])
    employee_sheet.append(["社員名", "合計作業時間", "合計分"])

    for row in summary["employee_rows"]:
        employee_sheet.append(
            [
                row["employee_name"],
                format_minutes(row["work_minutes"]),
                row["work_minutes"],
            ]
        )

    employee_data_end = employee_sheet.max_row
    employee_sheet.append(
        [
            "全社員合計",
            format_minutes(summary["total_minutes"]),
            summary["total_minutes"],
        ]
    )

    # 見出しと列幅を整えます。
    for sheet, header_row, total_row in [
        (category_sheet, 3, category_sheet.max_row),
        (employee_sheet, 3, employee_sheet.max_row),
    ]:
        sheet["A1"].font = Font(bold=True, size=14)

        for cell in sheet[header_row]:
            cell.font = Font(bold=True)

        for cell in sheet[total_row]:
            cell.font = Font(bold=True)

        sheet.freeze_panes = f"A{header_row + 1}"

    category_sheet.auto_filter.ref = f"A3:D{category_data_end}"
    category_sheet.column_dimensions["A"].width = 22
    category_sheet.column_dimensions["B"].width = 20
    category_sheet.column_dimensions["C"].width = 20
    category_sheet.column_dimensions["D"].width = 12

    employee_sheet.auto_filter.ref = f"A3:C{employee_data_end}"
    employee_sheet.column_dimensions["A"].width = 22
    employee_sheet.column_dimensions["B"].width = 20
    employee_sheet.column_dimensions["C"].width = 12

    output = BytesIO()
    workbook.save(output)
    output.seek(0)

    return output


@app.get("/reports/monthly-summary/export", tags=["月次集計"])
def export_monthly_summary(month: str = Query(...)):
    """指定月の作業時間を集計し、Excelファイルを返します。"""
    try:
        summary = get_monthly_summary_data(month)
        output = build_monthly_summary_excel(month, summary)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    except RuntimeError:
        raise HTTPException(
            status_code=500,
            detail="月次集計の照合に失敗しました。集計内容を確認してください。",
        )
    except Exception:
        raise HTTPException(
            status_code=500,
            detail="月次集計Excelの作成に失敗しました。",
        )

    filename = f"{month.replace('-', '')}月次集計.xlsx"

    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}",
            "Cache-Control": "no-store",
        },
    )


# 画面で使用する社員・作業分類・登録済み作業・Excel出力APIをFastAPIへ統一します。
from .compat_routes import router as compatibility_router

app.include_router(compatibility_router)
