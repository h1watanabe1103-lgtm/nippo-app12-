import sqlite3
from datetime import date
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


# データベースの場所と、作業時間のルールを設定します。
DB_PATH = Path(__file__).resolve().parents[2] / "nippo.db"
MIN_WORK_MINUTES = 8 * 60
MAX_WORK_MINUTES = 20 * 60
TIME_STEP_MINUTES = 15


app = FastAPI(
    title="日報管理API",
    description="日報の保存・取得・一覧表示を行うAPIです。入力チェックと時間集計も行います。",
    version="1.1.0",
)


# Next.jsからAPIを呼び出せるようにします。
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:3001",
    ],
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


def get_connection():
    """SQLiteに接続します。"""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def create_tables():
    """日報アプリで使うテーブルを作成します。"""
    conn = get_connection()

    try:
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
    finally:
        conn.close()


@app.on_event("startup")
def startup_event():
    create_tables()


def time_to_minutes(value: str) -> int:
    """HH:MMの時刻を分に変換します。"""
    parts = value.split(":")

    if len(value) != 5 or len(parts) != 2 or value[2] != ":":
        raise ValueError("時刻はHH:MM形式で入力してください。")

    if not parts[0].isdigit() or not parts[1].isdigit():
        raise ValueError("時刻はHH:MM形式で入力してください。")

    hours = int(parts[0])
    minutes = int(parts[1])

    if hours > 23 or minutes > 59:
        raise ValueError("正しい時刻を入力してください。")

    return hours * 60 + minutes


def format_minutes(total_minutes: int) -> str:
    """分を「○時間○分」の形にします。"""
    if total_minutes < 0:
        total_minutes = 0

    hours = total_minutes // 60
    minutes = total_minutes % 60

    return f"{hours}時間{minutes:02d}分"


def calculate_summary(items, early_minutes, overtime_minutes, late_early_out_minutes):
    """作業時間などを計算します。"""
    work_minutes = 0
    first_start = None
    last_end = None

    for item in items:
        # DBから取得した辞書と、入力チェック後のデータの両方に対応します。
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

    # 作業が1件もないときは、開始・終了時刻を0分にします。
    if first_start is None:
        first_start = 0

    if last_end is None:
        last_end = 0

    early_minutes = max(0, int(early_minutes))
    overtime_minutes = max(0, int(overtime_minutes))
    late_early_out_minutes = int(late_early_out_minutes)

    idle_minutes = last_end - first_start - work_minutes
    if idle_minutes < 0:
        idle_minutes = 0

    net_work_minutes = work_minutes - late_early_out_minutes
    if net_work_minutes < 0:
        net_work_minutes = 0

    early_overtime_minutes = early_minutes + overtime_minutes

    return {
        "workMinutes": work_minutes,
        "workTime": format_minutes(work_minutes),
        "earlyMinutes": early_minutes,
        "overtimeMinutes": overtime_minutes,
        "earlyOvertimeMinutes": early_overtime_minutes,
        "netWorkMinutes": net_work_minutes,
        "idleMinutes": idle_minutes,
        "earlyOvertimeTime": format_minutes(early_overtime_minutes),
        "netWorkTime": format_minutes(net_work_minutes),
        "idleTime": format_minutes(idle_minutes),
    }


def to_camel_case(name: str) -> str:
    """Pythonの名前をNext.jsで使う名前に変換します。"""
    words = name.split("_")
    new_name = words[0]

    for word in words[1:]:
        new_name = new_name + word.capitalize()

    return new_name


class ApiModel(BaseModel):
    # Python側のsnake_caseとNext.js側のcamelCaseの両方を受け付けます。
    model_config = ConfigDict(
        alias_generator=to_camel_case,
        populate_by_name=True,
    )


class UserCreate(ApiModel):
    name: str = Field(min_length=1, max_length=50)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        value = value.strip()

        if value == "":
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
        total_minutes = time_to_minutes(value)

        if total_minutes < MIN_WORK_MINUTES or total_minutes > MAX_WORK_MINUTES:
            raise ValueError("時刻は8:00〜20:00の範囲で入力してください。")

        if total_minutes % TIME_STEP_MINUTES != 0:
            raise ValueError("時刻は15分単位で入力してください。")

        return value

    @field_validator("category")
    @classmethod
    def validate_category(cls, value: str) -> str:
        value = value.strip()

        if value == "":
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
        # 2つの作業時間を1つずつ比べて、重なりがないか確認します。
        for first_number in range(len(self.items)):
            first_item = self.items[first_number]
            first_start = time_to_minutes(first_item.start_time)
            first_end = time_to_minutes(first_item.end_time)

            for second_number in range(first_number + 1, len(self.items)):
                second_item = self.items[second_number]
                second_start = time_to_minutes(second_item.start_time)
                second_end = time_to_minutes(second_item.end_time)

                if first_start < second_end and second_start < first_end:
                    raise ValueError(
                        f"{first_number + 1}行目と{second_number + 1}行目の作業時間が重なっています。"
                    )

        return self


def item_to_api(row):
    """DBの作業データを画面で使う形に変換します。"""
    item = {
        "id": str(row["id"]),
        "startTime": row["start_time"],
        "endTime": row["end_time"],
        "category": row["category"],
        "content": row["content"],
        "deliverable": row["deliverable"] or "",
        "isCompleted": bool(row["is_completed"]),
        "issueAndAction": row["issue_and_action"] or "",
    }

    return item


def load_report(conn, report_row):
    """日報1件と、その日報に登録されている作業を取得します。"""
    report_id = int(report_row["id"])

    item_rows = conn.execute(
        "SELECT * FROM report_items WHERE daily_report_id = ? ORDER BY sort_order, id",
        (report_id,),
    ).fetchall()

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


@app.post("/users", status_code=201, tags=["社員"])
def create_user(user: UserCreate):
    """社員を登録します。"""
    conn = get_connection()

    try:
        cursor = conn.execute(
            "INSERT INTO users (name) VALUES (?)",
            (user.name,),
        )
        conn.commit()

        return {"id": cursor.lastrowid, "name": user.name}
    except sqlite3.IntegrityError as error:
        conn.rollback()
        raise HTTPException(
            status_code=400,
            detail="社員を登録できませんでした。",
        ) from error
    finally:
        conn.close()


@app.post("/reports", status_code=201, tags=["日報"])
def create_report(report: DailyReportCreate, response: Response):
    """日報と作業内容を保存します。同じ社員・日付なら更新します。"""
    conn = get_connection()

    try:
        # 社員が登録されているか確認します。
        user = conn.execute(
            "SELECT id FROM users WHERE id = ?",
            (report.user_id,),
        ).fetchone()

        if user is None:
            raise HTTPException(
                status_code=404,
                detail="社員が見つかりません。先に社員を登録してください。",
            )

        # 同じ社員・日付の日報がすでにあるか確認します。
        existing = conn.execute(
            "SELECT id FROM daily_reports WHERE user_id = ? AND target_date = ?",
            (report.user_id, report.target_date.isoformat()),
        ).fetchone()

        if existing is not None and report.create_only:
            raise HTTPException(
                status_code=409,
                detail="この日付には既存の日報があります。別の日付を選択してください。",
            )

        if existing is not None:
            # すでに日報がある場合は、日報の内容を更新します。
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

            # 古い作業内容を削除して、新しい内容を登録します。
            conn.execute(
                "DELETE FROM report_items WHERE daily_report_id = ?",
                (report_id,),
            )

            mode = "updated"
        else:
            # 日報がない場合は、新しく登録します。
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

        # 日報に入力された作業内容を1件ずつ保存します。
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
    finally:
        conn.close()


@app.get("/reports/{report_id}", tags=["日報"])
def get_report(report_id: int):
    """日報IDを指定して、日報を1件取得します。"""
    conn = get_connection()

    try:
        report_row = conn.execute(
            "SELECT * FROM daily_reports WHERE id = ?",
            (report_id,),
        ).fetchone()

        if report_row is None:
            raise HTTPException(status_code=404, detail="日報が見つかりません。")

        report = load_report(conn, report_row)
        return {"report": report}
    finally:
        conn.close()


@app.get("/reports", tags=["日報"])
def list_reports(
    target_date: date | None = Query(default=None, alias="targetDate"),
    user_id: int | None = Query(default=None, alias="userId", gt=0),
):
    """日報一覧を取得します。日付と社員IDを指定すると、その日報を取得します。"""
    conn = get_connection()

    try:
        # 日付と社員IDの両方が指定された場合は、日報を1件取得します。
        if target_date is not None and user_id is not None:
            report_row = conn.execute(
                "SELECT * FROM daily_reports WHERE user_id = ? AND target_date = ?",
                (user_id, target_date.isoformat()),
            ).fetchone()

            if report_row is None:
                return {"report": None}

            report = load_report(conn, report_row)
            return {"report": report}

        # 条件に合う日報を一覧で取得します。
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
            reports.append(dict(row))

        return {"reports": reports}
    finally:
        conn.close()
