import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field


# backend/api/main.py から2階層上にあるプロジェクト直下のDBを使用します。
DB_PATH = Path(__file__).resolve().parents[2] / "nippo.db"

app = FastAPI(
    title="日報管理API",
    description="日報の保存・取得・一覧表示を行うAPIです。",
    version="1.0.0",
)


def get_connection():
    """SQLiteに接続します。値を渡すSQLでは ? を使用します。"""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def create_tables():
    """11月版の日報アプリで使用していた6つのテーブルを新規作成します。"""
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


class UserCreate(BaseModel):
    name: str = Field(min_length=1, max_length=50)


class WorkItemCreate(BaseModel):
    start_time: str
    end_time: str
    category: str
    content: str
    is_completed: bool = False
    deliverable: str = ""
    issue_and_action: str = ""


class DailyReportCreate(BaseModel):
    user_id: int = Field(gt=0)
    target_date: date
    reflection: str = ""
    early_minutes: int = 0
    overtime_minutes: int = 0
    late_early_out_minutes: int = 0
    items: list[WorkItemCreate] = Field(default_factory=list)


@app.post("/users", status_code=201, tags=["社員"])
def create_user(user: UserCreate):
    """空のDBから試せるように社員を1名登録します。"""
    name = user.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="社員名を入力してください。")

    with closing(get_connection()) as conn:
        try:
            cursor = conn.execute(
                "INSERT INTO users (name) VALUES (?)",
                (name,),
            )
            conn.commit()
            return {"id": cursor.lastrowid, "name": name}
        except sqlite3.IntegrityError as error:
            conn.rollback()
            raise HTTPException(status_code=400, detail="社員を登録できませんでした。") from error


@app.post("/reports", status_code=201, tags=["日報"])
def create_report(report: DailyReportCreate):
    """日報と日報の作業内容をDBに保存します。"""
    with closing(get_connection()) as conn:
        try:
            user = conn.execute(
                "SELECT id FROM users WHERE id = ?",
                (report.user_id,),
            ).fetchone()

            if user is None:
                raise HTTPException(status_code=404, detail="社員が見つかりません。先に社員を登録してください。")

            cursor = conn.execute(
                """
                INSERT INTO daily_reports (
                    user_id, target_date, reflection, early_minutes,
                    overtime_minutes, late_early_out_minutes, report_status
                )
                VALUES (?, ?, ?, ?, ?, ?, 'saved')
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
            report_id = cursor.lastrowid

            for index, item in enumerate(report.items, start=1):
                conn.execute(
                    """
                    INSERT INTO report_items (
                        daily_report_id, start_time, end_time, category,
                        content, is_completed, deliverable,
                        issue_and_action, sort_order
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
            return {"message": "日報を保存しました。", "report_id": report_id}

        except HTTPException:
            conn.rollback()
            raise
        except sqlite3.IntegrityError as error:
            conn.rollback()
            raise HTTPException(
                status_code=409,
                detail="同じ社員・日付の日報が既に登録されている可能性があります。",
            ) from error


@app.get("/reports/{report_id}", tags=["日報"])
def get_report(report_id: int):
    """日報IDを指定して、日報と作業内容を1件取得します。"""
    with closing(get_connection()) as conn:
        report = conn.execute(
            "SELECT * FROM daily_reports WHERE id = ?",
            (report_id,),
        ).fetchone()

        if report is None:
            raise HTTPException(status_code=404, detail="日報が見つかりません。")

        items = conn.execute(
            """
            SELECT * FROM report_items
            WHERE daily_report_id = ?
            ORDER BY sort_order, id
            """,
            (report_id,),
        ).fetchall()

        return {
            "report": dict(report),
            "items": [dict(item) for item in items],
        }


@app.get("/reports", tags=["日報"])
def list_reports(
    target_date: date | None = Query(default=None),
    user_id: int | None = Query(default=None, gt=0),
):
    """日報一覧を取得します。日付または社員IDで絞り込めます。"""
    with closing(get_connection()) as conn:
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
