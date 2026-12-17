import re
import sqlite3
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

DB_PATH = Path(__file__).resolve().parents[2] / "nippo.db"
MIN_WORK_MINUTES = 8 * 60
MAX_WORK_MINUTES = 20 * 60
TIME_STEP_MINUTES = 15

app = FastAPI(
    title="日報・業務計画書API",
    description="日報と業務計画書の保存・取得・複製を行うAPIです。入力チェックと時間集計も行います。",
    version="1.2.0",
)

# Next.js（localhost:3000）からFastAPI（localhost:8000）を呼び出せるようにします。
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000", "http://localhost:3001"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


def get_connection():
    """SQLiteに接続します。SQLに値を渡す場合は ? を使用します。"""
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


def time_to_minutes(value: str) -> int:
    """HH:MM形式の時刻を分に変換します。入力チェック済みの値を想定します。"""
    match = re.fullmatch(r"(\d{2}):(\d{2})", value)
    if not match:
        raise ValueError("時刻はHH:MM形式で入力してください。")
    return int(match.group(1)) * 60 + int(match.group(2))


def format_minutes(total_minutes: int) -> str:
    """分数を「○時間○分」の文字列にします。"""
    safe_minutes = max(0, int(total_minutes))
    hours, minutes = divmod(safe_minutes, 60)
    return f"{hours}時間{minutes:02d}分"


def calculate_summary(
    items: list[Any],
    early_minutes: int,
    overtime_minutes: int,
    late_early_out_minutes: int,
) -> dict[str, int | str]:
    """作業時間、早出・残業、正味時間、アイドル時間を計算します。"""
    durations: list[tuple[int, int]] = []
    for item in items:
        if isinstance(item, dict):
            start_time = item.get("start_time", item.get("startTime", ""))
            end_time = item.get("end_time", item.get("endTime", ""))
        else:
            start_time = item.start_time
            end_time = item.end_time
        start = time_to_minutes(start_time)
        end = time_to_minutes(end_time)
        durations.append((start, end))

    work_minutes = sum(end - start for start, end in durations)
    early_total = max(0, int(early_minutes))
    overtime_total = max(0, int(overtime_minutes))
    first_start = min((start for start, _ in durations), default=0)
    last_end = max((end for _, end in durations), default=0)
    idle_minutes = max(0, last_end - first_start - work_minutes)
    net_work_minutes = max(0, work_minutes - int(late_early_out_minutes))
    early_overtime = early_total + overtime_total

    return {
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


class ApiModel(BaseModel):
    # Next.js側のcamelCaseとPython側のsnake_caseの両方を受け付けます。
    model_config = ConfigDict(
        alias_generator=lambda name: re.sub(
            r"_([a-z])", lambda match: match.group(1).upper(), name
        ),
        populate_by_name=True,
    )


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
        match = re.fullmatch(r"(\d{2}):(\d{2})", value)
        if not match:
            raise ValueError("開始時刻と終了時刻はHH:MM形式で入力してください。")
        hours = int(match.group(1))
        minutes = int(match.group(2))
        if minutes > 59 or hours > 23:
            raise ValueError("正しい時刻を入力してください。")
        total = hours * 60 + minutes
        if total < MIN_WORK_MINUTES or total > MAX_WORK_MINUTES:
            raise ValueError("時刻は8:00〜20:00の範囲で入力してください。")
        if total % TIME_STEP_MINUTES != 0:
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
        sorted_items = sorted(
            enumerate(self.items, start=1),
            key=lambda pair: time_to_minutes(pair[1].start_time),
        )
        for index in range(1, len(sorted_items)):
            previous_number, previous = sorted_items[index - 1]
            current_number, current = sorted_items[index]
            if time_to_minutes(current.start_time) < time_to_minutes(previous.end_time):
                raise ValueError(
                    f"{previous_number}行目と{current_number}行目の作業時間が重なっています。"
                )
        return self



class PlanItemCreate(ApiModel):
    """業務計画書の予定1行です。時間帯は0:午前、1:午後前半、2:午後後半です。"""

    time_slot: int = Field(ge=0, le=2)
    category: str = Field(min_length=1, max_length=30)
    task_name: str = Field(min_length=1, max_length=200)
    estimated_minutes: int = Field(default=15, ge=0)
    deadline: str = Field(default="", max_length=50)
    remarks: str = Field(default="", max_length=500)

    @field_validator("category", "task_name")
    @classmethod
    def validate_plan_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("作業分類と作業名を入力してください。")
        return value


class PlanCreate(ApiModel):
    user_id: int = Field(gt=0)
    target_date: date
    proposal_count: int = Field(default=0, ge=0)
    result_check_count: int = Field(default=0, ge=0)
    priority_response: str = Field(default="", max_length=2000)
    items: list[PlanItemCreate] = Field(default_factory=list, max_length=6)


class PlanCopyPrevious(ApiModel):
    user_id: int = Field(gt=0)
    target_date: date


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
    report_id = int(report_row["id"])
    item_rows = conn.execute(
        "SELECT * FROM report_items WHERE daily_report_id = ? ORDER BY sort_order, id",
        (report_id,),
    ).fetchall()
    items = [item_to_api(row) for row in item_rows]
    summary = calculate_summary(
        items,
        int(report_row["early_minutes"] or 0),
        int(report_row["overtime_minutes"] or 0),
        int(report_row["late_early_out_minutes"] or 0),
    )

    return {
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



def plan_item_to_api(row: sqlite3.Row) -> dict[str, Any]:
    """DBの予定行をcamelCaseに変換します。"""
    return {
        "id": str(row["id"]),
        "timeSlot": int(row["time_slot"]),
        "category": row["category"],
        "taskName": row["task_name"],
        "estimatedMinutes": int(row["estimated_minutes"] or 0),
        "deadline": row["deadline"] or "",
        "remarks": row["remarks"] or "",
    }


def load_plan(conn: sqlite3.Connection, plan_row: sqlite3.Row) -> dict[str, Any]:
    """業務計画書と予定行を1件取得します。"""
    plan_id = int(plan_row["id"])
    item_rows = conn.execute(
        """
        SELECT * FROM plan_items
        WHERE daily_report_id = ?
        ORDER BY time_slot, sort_order, id
        """,
        (plan_id,),
    ).fetchall()

    return {
        "planId": plan_id,
        "targetDate": plan_row["target_date"],
        "userId": int(plan_row["user_id"]),
        "proposalCount": int(plan_row["proposal_count"] or 0),
        "resultCheckCount": int(plan_row["result_check_count"] or 0),
        "priorityResponse": plan_row["priority_response"] or "",
        "items": [plan_item_to_api(row) for row in item_rows],
    }


@app.post("/users", status_code=201, tags=["社員"])
def create_user(user: UserCreate):
    """空のDBから試せるように社員を登録します。"""
    with closing(get_connection()) as conn:
        try:
            cursor = conn.execute("INSERT INTO users (name) VALUES (?)", (user.name,))
            conn.commit()
            return {"id": cursor.lastrowid, "name": user.name}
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

            return {
                "message": "既存の日報を更新しました。" if mode == "updated" else "日報を保存しました。",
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

        rows = conn.execute(
            """
            SELECT
                dr.id,
                dr.user_id,
                u.name AS user_name,
                dr.target_date,
                dr.reflection,
                dr.report_status,
                COUNT(ri.id) AS item_count
            FROM daily_reports AS dr
            INNER JOIN users AS u ON u.id = dr.user_id
            LEFT JOIN report_items AS ri ON ri.daily_report_id = dr.id
            WHERE (? IS NULL OR dr.target_date = ?)
              AND (? IS NULL OR dr.user_id = ?)
            GROUP BY dr.id
            ORDER BY dr.target_date DESC, dr.id DESC
            """,
            (
                target_date.isoformat() if target_date else None,
                target_date.isoformat() if target_date else None,
                user_id,
                user_id,
            ),
        ).fetchall()
        return {"reports": [dict(row) for row in rows]}


@app.post("/plans", status_code=201, tags=["業務計画書"])
def create_plan(plan: PlanCreate, response: Response):
    """業務計画書を保存します。同じ社員・日付の計画書は更新します。"""
    with closing(get_connection()) as conn:
        try:
            user = conn.execute(
                "SELECT id FROM users WHERE id = ?",
                (plan.user_id,),
            ).fetchone()
            if user is None:
                raise HTTPException(
                    status_code=404,
                    detail="社員が見つかりません。先に社員を登録してください。",
                )

            existing = conn.execute(
                """
                SELECT id, plan_status
                FROM daily_reports
                WHERE user_id = ? AND target_date = ?
                """,
                (plan.user_id, plan.target_date.isoformat()),
            ).fetchone()

            if existing:
                plan_id = int(existing["id"])
                existing_items = conn.execute(
                    "SELECT 1 FROM plan_items WHERE daily_report_id = ? LIMIT 1",
                    (plan_id,),
                ).fetchone()
                was_saved = existing["plan_status"] != "draft" or existing_items is not None

                conn.execute(
                    """
                    UPDATE daily_reports
                    SET proposal_count = ?, result_check_count = ?,
                        priority_response = ?, plan_status = 'saved',
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                    """,
                    (
                        plan.proposal_count,
                        plan.result_check_count,
                        plan.priority_response,
                        plan_id,
                    ),
                )
                conn.execute(
                    "DELETE FROM plan_items WHERE daily_report_id = ?",
                    (plan_id,),
                )
                mode = "updated" if was_saved else "created"
            else:
                cursor = conn.execute(
                    """
                    INSERT INTO daily_reports (
                        user_id, target_date, proposal_count, result_check_count,
                        priority_response, report_status, plan_status
                    )
                    VALUES (?, ?, ?, ?, ?, 'draft', 'saved')
                    """,
                    (
                        plan.user_id,
                        plan.target_date.isoformat(),
                        plan.proposal_count,
                        plan.result_check_count,
                        plan.priority_response,
                    ),
                )
                plan_id = int(cursor.lastrowid)
                mode = "created"

            for index, item in enumerate(plan.items, start=1):
                conn.execute(
                    """
                    INSERT INTO plan_items (
                        daily_report_id, time_slot, category, task_name,
                        estimated_minutes, deadline, remarks, sort_order
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        plan_id,
                        item.time_slot,
                        item.category,
                        item.task_name,
                        item.estimated_minutes,
                        item.deadline,
                        item.remarks,
                        index,
                    ),
                )

            conn.commit()
            if mode == "updated":
                response.status_code = 200

            return {
                "message": (
                    "既存の業務計画書を更新しました。"
                    if mode == "updated"
                    else "業務計画書を保存しました。"
                ),
                "planId": plan_id,
                "mode": mode,
            }
        except HTTPException:
            conn.rollback()
            raise
        except sqlite3.IntegrityError as error:
            conn.rollback()
            raise HTTPException(
                status_code=409,
                detail="業務計画書を保存できませんでした。",
            ) from error


@app.get("/plans", tags=["業務計画書"])
def list_plans(
    target_date: date | None = Query(default=None, alias="targetDate"),
    user_id: int | None = Query(default=None, alias="userId", gt=0),
):
    """業務計画書を取得します。targetDateとuserIdを指定すると1件を返します。"""
    with closing(get_connection()) as conn:
        if target_date is not None and user_id is not None:
            plan_row = conn.execute(
                """
                SELECT * FROM daily_reports
                WHERE user_id = ? AND target_date = ? AND plan_status != 'draft'
                """,
                (user_id, target_date.isoformat()),
            ).fetchone()
            if plan_row is None:
                return {"plan": None}
            return {"plan": load_plan(conn, plan_row)}

        rows = conn.execute(
            """
            SELECT
                dr.id AS planId,
                dr.user_id AS userId,
                u.name AS userName,
                dr.target_date AS targetDate,
                dr.proposal_count AS proposalCount,
                dr.result_check_count AS resultCheckCount,
                dr.priority_response AS priorityResponse,
                COUNT(pi.id) AS itemCount
            FROM daily_reports AS dr
            INNER JOIN users AS u ON u.id = dr.user_id
            LEFT JOIN plan_items AS pi ON pi.daily_report_id = dr.id
            WHERE dr.plan_status != 'draft'
              AND (? IS NULL OR dr.target_date = ?)
              AND (? IS NULL OR dr.user_id = ?)
            GROUP BY dr.id
            ORDER BY dr.target_date DESC, dr.id DESC
            """,
            (
                target_date.isoformat() if target_date else None,
                target_date.isoformat() if target_date else None,
                user_id,
                user_id,
            ),
        ).fetchall()
        return {"plans": [dict(row) for row in rows]}


@app.get("/plans/{plan_id}", tags=["業務計画書"])
def get_plan(plan_id: int):
    """業務計画書IDを指定して、計画書と予定行を1件取得します。"""
    with closing(get_connection()) as conn:
        plan_row = conn.execute(
            """
            SELECT * FROM daily_reports
            WHERE id = ? AND plan_status != 'draft'
            """,
            (plan_id,),
        ).fetchone()
        if plan_row is None:
            raise HTTPException(status_code=404, detail="業務計画書が見つかりません。")
        return {"plan": load_plan(conn, plan_row)}


@app.post("/plans/copy-previous", status_code=201, tags=["業務計画書"])
def copy_previous_plan(request: PlanCopyPrevious, response: Response):
    """指定日の前日分を取得し、日付を変更して業務計画書を複製します。"""
    previous_date = request.target_date - timedelta(days=1)

    with closing(get_connection()) as conn:
        source_row = conn.execute(
            """
            SELECT * FROM daily_reports
            WHERE user_id = ? AND target_date = ? AND plan_status != 'draft'
            """,
            (request.user_id, previous_date.isoformat()),
        ).fetchone()

        if source_row is None:
            raise HTTPException(
                status_code=404,
                detail="前日分の業務計画書が見つかりません。",
            )

        source_plan = load_plan(conn, source_row)

    copied_plan = PlanCreate(
        userId=request.user_id,
        targetDate=request.target_date.isoformat(),
        proposalCount=source_plan["proposalCount"],
        resultCheckCount=source_plan["resultCheckCount"],
        priorityResponse=source_plan["priorityResponse"],
        items=source_plan["items"],
    )
    saved = create_plan(copied_plan, response)
    return {
        **saved,
        "message": "前日分の業務計画書を複製しました。",
        "sourceDate": previous_date.isoformat(),
        "targetDate": request.target_date.isoformat(),
    }

