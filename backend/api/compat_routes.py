"""Next.js画面から移行したAPI互換ルートです。データ処理はFastAPI側で行います。"""
from contextlib import closing
from datetime import date
from io import BytesIO
import re
from urllib.parse import quote

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import ValidationError
from openpyxl import load_workbook

from .main import (
    DB_PATH,
    TEMPLATE_PATH,
    WORK_CATEGORIES,
    ApiModel,
    BusinessPlanInput,
    DailyReportCreate,
    UserCreate,
    app,
    build_business_plan_excel,
    calculate_summary,
    get_connection,
    load_business_plan,
    load_report,
    time_to_minutes,
    validate_business_plan,
)

router = APIRouter()
STANDARD_CATEGORIES = ["開発", "設計", "調査", "会議", "レビュー", "問い合わせ対応", "その他"]


def _user_exists(conn, user_id: int) -> bool:
    row = conn.execute("SELECT id FROM users WHERE id = ?", (user_id,)).fetchone()
    return row is not None


def _allowed_categories(conn, user_id: int) -> list[str]:
    categories = list(STANDARD_CATEGORIES)
    rows = conn.execute(
        "SELECT name FROM user_work_categories WHERE user_id = ? ORDER BY id",
        (user_id,),
    ).fetchall()
    for row in rows:
        name = str(row["name"] or "")
        if name and name not in categories:
            categories.append(name)
    return categories


def _saved_item_to_api(row) -> dict:
    return {
        "id": int(row["id"]),
        "userId": int(row["user_id"]),
        "name": str(row["name"] or ""),
        "startTime": str(row["start_time"] or ""),
        "endTime": str(row["end_time"] or ""),
        "category": str(row["category"] or ""),
        "content": str(row["content"] or ""),
        "deliverable": str(row["deliverable"] or ""),
        "isCompleted": bool(row["is_completed"]),
        "issueAndAction": str(row["issue_and_action"] or ""),
    }


def _parse_saved_item(body) -> tuple[dict | None, str | None]:
    if not isinstance(body, dict):
        return None, "入力データの形式が正しくありません。"

    required_strings = [
        "name", "startTime", "endTime", "category",
        "content", "deliverable", "issueAndAction",
    ]
    for key in required_strings:
        if not isinstance(body.get(key), str):
            return None, "登録名・時間・作業分類・作業内容を確認してください。"

    user_id = body.get("userId")
    if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id <= 0:
        return None, "社員の指定が正しくありません。"
    if not isinstance(body.get("isCompleted"), bool):
        return None, "入力データの形式が正しくありません。"

    name = body["name"].strip()
    category = body["category"].strip()
    content = body["content"].strip()
    deliverable = body["deliverable"].strip()
    issue_and_action = body["issueAndAction"].strip()
    start_time = body["startTime"]
    end_time = body["endTime"]

    def saved_time_to_minutes(value: str):
        if not re.fullmatch(r"\d{2}:\d{2}", value):
            return None
        hour = int(value[:2])
        minute = int(value[3:])
        if hour == 24 and minute == 0:
            return 1440
        if hour > 23 or minute not in (0, 15, 30, 45):
            return None
        return hour * 60 + minute

    start = saved_time_to_minutes(start_time)
    end = saved_time_to_minutes(end_time)
    if (
        not name or len(name) > 60 or re.search(r"[\x00-\x1f\x7f]", name)
        or start is None or end is None
        or start < 8 * 60 or start >= 24 * 60 or end <= start or end > 24 * 60
        or not content or len(content) > 2000
        or len(deliverable) > 1000 or len(issue_and_action) > 2000
    ):
        return None, "登録名・時間・作業分類・作業内容を確認してください。時間は15分単位で入力してください。"

    return {
        "userId": user_id,
        "name": name,
        "startTime": start_time,
        "endTime": end_time,
        "category": category,
        "content": content,
        "deliverable": deliverable,
        "isCompleted": body["isCompleted"],
        "issueAndAction": issue_and_action,
    }, None


def _empty_plan(target_date: str, user_id: int) -> BusinessPlanInput:
    return BusinessPlanInput.model_validate({
        "targetDate": target_date,
        "userId": user_id,
        "proposalCount": 0,
        "resultCheckCount": 0,
        "priorityResponse": "",
        "slots": {"1": [], "2": [], "3": []},
    })


def _make_workbook(plan: BusinessPlanInput, user_name: str, daily_report=None) -> BytesIO:
    if not TEMPLATE_PATH.is_file():
        raise FileNotFoundError(f"Excel雛形が見つかりません: {TEMPLATE_PATH}")

    workbook = load_workbook(TEMPLATE_PATH)
    try:
        if "業務計画書" in workbook.sheetnames:
            plan_sheet = workbook["業務計画書"]
        elif len(workbook.worksheets) >= 2:
            plan_sheet = workbook.worksheets[1]
        else:
            raise ValueError("テンプレートに業務計画書シートがありません。")

        if "日報" in workbook.sheetnames:
            daily_sheet = workbook["日報"]
        else:
            daily_sheet = workbook.worksheets[0]

        target_date = date.fromisoformat(plan.target_date)
        planned_date = date.fromisoformat(plan.target_date)
        # 既存FastAPIの営業日計算を使用します。
        from .main import get_next_japanese_business_day, minutes_to_label
        planned_date = get_next_japanese_business_day(target_date)

        plan_sheet["G3"] = f"：　{target_date.year}年　{target_date.month}月　{target_date.day}日"
        plan_sheet["G4"] = user_name
        plan_sheet["B5"] = f"{planned_date.month}月  {planned_date.day}日に行なう業務です"

        total_minutes = 0
        section_rows = {1: 7, 2: 14, 3: 21}
        for band_id in (1, 2, 3):
            for index in range(6):
                row_number = section_rows[band_id] + index
                tasks = plan.slots[str(band_id)]
                task = tasks[index] if index < len(tasks) else None
                if task is None:
                    for column in ("B", "C", "D", "F", "G"):
                        plan_sheet[f"{column}{row_number}"] = None
                else:
                    plan_sheet[f"B{row_number}"] = task.category
                    plan_sheet[f"C{row_number}"] = task.task_name.strip()
                    plan_sheet[f"D{row_number}"] = (
                        None if task.estimated_minutes is None
                        else minutes_to_label(int(task.estimated_minutes))
                    )
                    plan_sheet[f"F{row_number}"] = task.deadline.strip()
                    plan_sheet[f"G{row_number}"] = task.remarks.strip()
                    if task.estimated_minutes is not None:
                        total_minutes += int(task.estimated_minutes)
                plan_sheet[f"E{row_number}"] = None
                plan_sheet[f"H{row_number}"] = None
        plan_sheet["D28"] = minutes_to_label(total_minutes)

        if daily_report is not None:
            year, month, day = daily_report.target_date.year, daily_report.target_date.month, daily_report.target_date.day
            daily_sheet["AD1"] = year
            daily_sheet["AF1"] = month
            daily_sheet["AI1"] = day
            daily_sheet["AC2"] = user_name
            daily_sheet["Z9"] = daily_report.reflection or ""

            def template_row(minute: int):
                if minute < 8 * 60 or minute >= 24 * 60:
                    return None
                if minute < 9 * 60:
                    return 9 + (minute - 8 * 60) // 30
                if minute < 18 * 60:
                    return 11 + (minute - 9 * 60) // 15
                return 47 + (minute - 18 * 60) // 60

            sorted_items = sorted(
                daily_report.items,
                key=lambda item: time_to_minutes(item.start_time),
            )
            grouped = {}
            detail_slots = [
                ("J57", "M57", "O57"), ("J59", "M59", "O59"),
                ("S57", "V57", "X57"), ("S59", "V59", "X59"),
                ("AB57", "AG57", "AI57"), ("AB59", "AG59", "AI59"),
            ]
            placements = []
            for item in sorted_items:
                start = time_to_minutes(item.start_time)
                end = time_to_minutes(item.end_time)
                start_row = template_row(start)
                end_row = template_row(end - 1)
                if start_row is None or end_row is None or end_row < start_row:
                    continue
                duration = end - start
                grouped.setdefault(start_row, []).append((item, duration))
                placements.append((item, duration))

            for row_number, entries in grouped.items():
                daily_sheet[f"G{row_number}"] = "\n".join(item.category for item, _ in entries if item.category)
                daily_sheet[f"K{row_number}"] = "\n".join(item.content for item, _ in entries if item.content)
                daily_sheet[f"N{row_number}"] = "\n".join(f"{duration // 60}:{duration % 60:02d}" for _, duration in entries)
                daily_sheet[f"Q{row_number}"] = "\n".join("完" if item.is_completed else "未" for item, _ in entries)
                daily_sheet[f"R{row_number}"] = "\n".join(item.deliverable for item, _ in entries if item.deliverable)
                daily_sheet[f"T{row_number}"] = "\n".join(item.issue_and_action for item, _ in entries if item.issue_and_action)

            for index, (item, duration) in enumerate(placements[:len(detail_slots)]):
                text_cell, hour_cell, minute_cell = detail_slots[index]
                daily_sheet[text_cell] = item.content.strip() or item.category
                daily_sheet[hour_cell] = duration // 60
                daily_sheet[minute_cell] = duration % 60

            summary = calculate_summary(
                daily_report.items,
                daily_report.early_minutes,
                daily_report.overtime_minutes,
                daily_report.late_early_out_minutes,
            )
            daily_sheet["H55"] = summary["workMinutes"] // 60
            daily_sheet["J55"] = summary["workMinutes"] % 60
            early_total = summary["earlyOvertimeMinutes"]
            daily_sheet["M55"] = early_total // 60
            daily_sheet["O55"] = early_total % 60
            daily_sheet["U55"] = daily_report.late_early_out_minutes
            daily_sheet["Z55"] = summary["netWorkMinutes"] // 60
            daily_sheet["AB55"] = summary["netWorkMinutes"] % 60
            daily_sheet["AI55"] = summary["idleMinutes"]

        output = BytesIO()
        workbook.save(output)
        output.seek(0)
        return output
    finally:
        workbook.close()


def _file_response(output: BytesIO, filename: str):
    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}",
            "Cache-Control": "no-store",
        },
    )


@router.get("/users", tags=["社員"])
def list_users():
    with closing(get_connection()) as conn:
        rows = conn.execute("SELECT id, name FROM users ORDER BY id").fetchall()
        return {"users": [{"id": int(row["id"]), "name": str(row["name"])} for row in rows]}


@router.patch("/users", tags=["社員"])
async def update_user(request: Request):
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "送信データを読み取れませんでした。"}, status_code=400)
    if not isinstance(body, dict):
        return JSONResponse({"error": "入力データの形式が正しくありません。"}, status_code=400)
    user_id = body.get("id")
    name = body.get("name")
    if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id <= 0 or not isinstance(name, str):
        return JSONResponse({"error": "社員の指定または氏名が正しくありません。"}, status_code=400)
    name = name.strip()
    if not name or len(name) > 50 or re.search(r"[\x00-\x1f\x7f]", name):
        return JSONResponse({"error": "氏名は1～50文字で入力してください。"}, status_code=400)
    with closing(get_connection()) as conn:
        if not _user_exists(conn, user_id):
            return JSONResponse({"error": "指定された社員が見つかりません。"}, status_code=404)
        duplicate = conn.execute(
            "SELECT id FROM users WHERE name = ? COLLATE NOCASE AND id <> ? LIMIT 1",
            (name, user_id),
        ).fetchone()
        if duplicate:
            return JSONResponse({"error": "同じ名前が既に登録されています。"}, status_code=409)
        conn.execute("UPDATE users SET name = ? WHERE id = ?", (name, user_id))
        conn.commit()
    return {"user": {"id": user_id, "name": name}}


@router.get("/work-categories", tags=["作業分類"])
def list_work_categories(user_id: int = Query(..., alias="userId", gt=0)):
    with closing(get_connection()) as conn:
        if not _user_exists(conn, user_id):
            return JSONResponse({"error": "指定された社員が見つかりません。"}, status_code=404)
        rows = conn.execute(
            """
            SELECT uwc.name,
              (SELECT COUNT(*) FROM report_items ri
               INNER JOIN daily_reports dr ON dr.id = ri.daily_report_id
               WHERE dr.user_id = uwc.user_id AND ri.category = uwc.name)
              + (SELECT COUNT(*) FROM saved_work_items swi
                 WHERE swi.user_id = uwc.user_id AND swi.category = uwc.name) AS usage_count
            FROM user_work_categories uwc
            WHERE uwc.user_id = ? ORDER BY uwc.id
            """,
            (user_id,),
        ).fetchall()
        custom = [{"name": str(row["name"]), "usageCount": int(row["usage_count"] or 0)} for row in rows]
        categories = list(STANDARD_CATEGORIES)
        for item in custom:
            if item["name"] not in categories:
                categories.append(item["name"])
        return {"categories": categories, "customCategories": custom}


@router.post("/work-categories", tags=["作業分類"])
async def create_work_category(request: Request):
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "送信データを読み取れませんでした。"}, status_code=400)
    if not isinstance(body, dict) or not isinstance(body.get("userId"), int) or not isinstance(body.get("name"), str):
        return JSONResponse({"error": "入力データの形式が正しくありません。"}, status_code=400)
    user_id = body["userId"]
    name = body["name"].strip()
    if user_id <= 0 or not name or len(name) > 30 or re.search(r"[\x00-\x1f\x7f]", name):
        return JSONResponse({"error": "作業分類は1～30文字で入力してください。"}, status_code=400)
    if name.casefold() in {category.casefold() for category in STANDARD_CATEGORIES}:
        return JSONResponse({"error": "この作業分類は標準分類に登録済みです。"}, status_code=409)
    with closing(get_connection()) as conn:
        if not _user_exists(conn, user_id):
            return JSONResponse({"error": "指定された社員が見つかりません。"}, status_code=404)
        try:
            conn.execute("INSERT INTO user_work_categories (user_id, name) VALUES (?, ?)", (user_id, name))
            conn.commit()
        except Exception:
            conn.rollback()
            return JSONResponse({"error": "この社員には同じ作業分類が既に登録されています。"}, status_code=409)
    return JSONResponse({"category": name}, status_code=201)


@router.delete("/work-categories", tags=["作業分類"])
async def delete_work_category(request: Request):
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "送信データを読み取れませんでした。"}, status_code=400)
    if not isinstance(body, dict) or not isinstance(body.get("userId"), int) or not isinstance(body.get("name"), str):
        return JSONResponse({"error": "入力データの形式が正しくありません。"}, status_code=400)
    user_id = body["userId"]
    name = body["name"].strip()
    if user_id <= 0 or not name:
        return JSONResponse({"error": "削除する作業分類を指定してください。"}, status_code=400)
    if name.casefold() in {category.casefold() for category in STANDARD_CATEGORIES}:
        return JSONResponse({"error": "標準作業分類は削除できません。"}, status_code=403)
    with closing(get_connection()) as conn:
        if not _user_exists(conn, user_id):
            return JSONResponse({"error": "指定された社員が見つかりません。"}, status_code=404)
        category = conn.execute(
            "SELECT id, name FROM user_work_categories WHERE user_id = ? AND name = ? COLLATE NOCASE",
            (user_id, name),
        ).fetchone()
        if category is None:
            return JSONResponse({"error": "削除する作業分類が見つかりません。"}, status_code=404)
        usage = conn.execute(
            """
            SELECT COUNT(*) AS count FROM (
              SELECT ri.id FROM report_items ri
              INNER JOIN daily_reports dr ON dr.id = ri.daily_report_id
              WHERE dr.user_id = ? AND ri.category = ?
              UNION ALL
              SELECT id FROM saved_work_items WHERE user_id = ? AND category = ?
            )
            """,
            (user_id, category["name"], user_id, category["name"]),
        ).fetchone()
        usage_count = int(usage["count"] or 0)
        if usage_count:
            return JSONResponse({
                "error": "この作業分類は保存済みの日報または登録済み作業で使用中のため削除できません。",
                "usageCount": usage_count,
            }, status_code=409)
        conn.execute("DELETE FROM user_work_categories WHERE id = ? AND user_id = ?", (category["id"], user_id))
        conn.commit()
    return {"category": name, "message": "作業分類を削除しました。"}


@router.get("/saved-work-items", tags=["登録済み作業"])
def list_saved_work_items(user_id: int = Query(..., alias="userId", gt=0)):
    with closing(get_connection()) as conn:
        if not _user_exists(conn, user_id):
            return JSONResponse({"error": "指定された社員が見つかりません。"}, status_code=404)
        rows = conn.execute(
            """
            SELECT id, user_id, name, start_time, end_time, category, content,
                   deliverable, is_completed, issue_and_action
            FROM saved_work_items WHERE user_id = ? ORDER BY name COLLATE NOCASE, id
            """,
            (user_id,),
        ).fetchall()
        return {
            "items": [_saved_item_to_api(row) for row in rows],
            "categories": _allowed_categories(conn, user_id),
        }


@router.post("/saved-work-items", tags=["登録済み作業"])
async def create_saved_work_item(request: Request):
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "送信データを読み取れませんでした。"}, status_code=400)
    item, error = _parse_saved_item(body)
    if error:
        return JSONResponse({"error": error}, status_code=400)
    with closing(get_connection()) as conn:
        if not _user_exists(conn, item["userId"]):
            return JSONResponse({"error": "指定された社員が見つかりません。"}, status_code=404)
        if item["category"] not in _allowed_categories(conn, item["userId"]):
            return JSONResponse({"error": "選択した作業分類は、この社員に登録されていません。"}, status_code=400)
        try:
            cursor = conn.execute(
                """INSERT INTO saved_work_items
                   (user_id, name, start_time, end_time, category, content, deliverable, is_completed, issue_and_action)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    item["userId"], item["name"], item["startTime"], item["endTime"],
                    item["category"], item["content"], item["deliverable"],
                    int(item["isCompleted"]), item["issueAndAction"],
                ),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            return JSONResponse({"error": "同じ登録名の作業が既にあります。登録名を変更してください。"}, status_code=409)
        row = conn.execute(
            """SELECT id, user_id, name, start_time, end_time, category, content,
                      deliverable, is_completed, issue_and_action
               FROM saved_work_items WHERE id = ?""",
            (cursor.lastrowid,),
        ).fetchone()
    return JSONResponse({"item": _saved_item_to_api(row), "message": "作業を登録しました。"}, status_code=201)


@router.put("/saved-work-items", tags=["登録済み作業"])
async def update_saved_work_item(request: Request):
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "送信データを読み取れませんでした。"}, status_code=400)
    if not isinstance(body, dict) or not isinstance(body.get("id"), int) or body["id"] <= 0:
        return JSONResponse({"error": "編集する作業を指定してください。"}, status_code=400)
    item, error = _parse_saved_item(body)
    if error:
        return JSONResponse({"error": error}, status_code=400)
    with closing(get_connection()) as conn:
        if not _user_exists(conn, item["userId"]):
            return JSONResponse({"error": "指定された社員が見つかりません。"}, status_code=404)
        if item["category"] not in _allowed_categories(conn, item["userId"]):
            return JSONResponse({"error": "選択した作業分類は、この社員に登録されていません。"}, status_code=400)
        try:
            conn.execute(
                """UPDATE saved_work_items
                   SET name = ?, start_time = ?, end_time = ?, category = ?, content = ?,
                       deliverable = ?, is_completed = ?, issue_and_action = ?, updated_at = CURRENT_TIMESTAMP
                   WHERE id = ? AND user_id = ?""",
                (
                    item["name"], item["startTime"], item["endTime"], item["category"],
                    item["content"], item["deliverable"], int(item["isCompleted"]),
                    item["issueAndAction"], body["id"], item["userId"],
                ),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            return JSONResponse({"error": "同じ登録名の作業が既にあります。登録名を変更してください。"}, status_code=409)
        row = conn.execute(
            """SELECT id, user_id, name, start_time, end_time, category, content,
                      deliverable, is_completed, issue_and_action
               FROM saved_work_items WHERE id = ? AND user_id = ?""",
            (body["id"], item["userId"]),
        ).fetchone()
        if row is None:
            return JSONResponse({"error": "編集する作業が見つかりません。"}, status_code=404)
    return {"item": _saved_item_to_api(row), "message": "登録済み作業を更新しました。"}


@router.delete("/saved-work-items", tags=["登録済み作業"])
async def delete_saved_work_item(request: Request):
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "送信データを読み取れませんでした。"}, status_code=400)
    if not isinstance(body, dict) or not isinstance(body.get("userId"), int) or not isinstance(body.get("id"), int):
        return JSONResponse({"error": "削除する作業の指定が正しくありません。"}, status_code=400)
    with closing(get_connection()) as conn:
        if not _user_exists(conn, body["userId"]):
            return JSONResponse({"error": "指定された社員が見つかりません。"}, status_code=404)
        cursor = conn.execute(
            "DELETE FROM saved_work_items WHERE id = ? AND user_id = ?",
            (body["id"], body["userId"]),
        )
        if cursor.rowcount == 0:
            return JSONResponse({"error": "削除する作業が見つかりません。"}, status_code=404)
        conn.commit()
    return {"message": "登録済み作業を削除しました。"}


def _get_print_data(conn, user_id: int, target_date: str):
    report_row = conn.execute(
        "SELECT * FROM daily_reports WHERE user_id = ? AND target_date = ?",
        (user_id, target_date),
    ).fetchone()
    if report_row is None:
        return None, None, None
    user = conn.execute("SELECT name FROM users WHERE id = ?", (user_id,)).fetchone()
    if user is None:
        return None, None, None
    plan_data = load_business_plan(conn, user_id, target_date)
    if plan_data is None:
        plan = _empty_plan(target_date, user_id)
    else:
        plan = BusinessPlanInput.model_validate(plan_data)

    item_count = conn.execute(
        "SELECT COUNT(*) AS count FROM report_items WHERE daily_report_id = ?",
        (report_row["id"],),
    ).fetchone()["count"]
    has_daily = (
        report_row["report_status"] in ("saved", "submitted")
        or int(item_count or 0) > 0
        or bool(report_row["reflection"])
        or int(report_row["early_minutes"] or 0) != 0
        or int(report_row["overtime_minutes"] or 0) != 0
        or int(report_row["late_early_out_minutes"] or 0) != 0
    )
    daily = DailyReportCreate.model_validate(load_report(conn, report_row)) if has_daily else None
    return plan, daily, str(user["name"])


@router.post("/print/daily", tags=["Excel出力"])
async def export_daily_report(request: Request):
    try:
        body = await request.json()
        daily = DailyReportCreate.model_validate(body)
    except (Exception, ValidationError):
        return JSONResponse({"error": "日報データの形式が正しくありません。"}, status_code=400)
    try:
        with closing(get_connection()) as conn:
            user = conn.execute("SELECT name FROM users WHERE id = ?", (daily.user_id,)).fetchone()
            if user is None:
                return JSONResponse({"error": "選択された社員が見つかりません。"}, status_code=404)
            plan_data = load_business_plan(conn, daily.user_id, daily.target_date.isoformat())
            plan = BusinessPlanInput.model_validate(plan_data) if plan_data else _empty_plan(daily.target_date.isoformat(), daily.user_id)
            user_name = str(user["name"])
        output = _make_workbook(plan, user_name, daily)
        filename = f"{daily.target_date.strftime('%m%d')}日報{re.sub(r'[<>:"|?*/\\\s]', '', user_name)}.xlsx"
        return _file_response(output, filename)
    except FileNotFoundError:
        return JSONResponse({"error": "Excel雛形が見つかりません。"}, status_code=500)
    except Exception:
        return JSONResponse({"error": "日報Excelの作成に失敗しました。"}, status_code=500)


@router.post("/print/plan", tags=["Excel出力"])
async def export_plan_and_daily_report(request: Request):
    try:
        body = await request.json()
        plan = BusinessPlanInput.model_validate(body)
    except (Exception, ValidationError):
        return JSONResponse({"error": "業務計画データの形式が正しくありません。"}, status_code=400)
    errors = validate_business_plan(plan)
    if errors:
        return JSONResponse({"errors": errors}, status_code=400)
    try:
        with closing(get_connection()) as conn:
            user = conn.execute("SELECT name FROM users WHERE id = ?", (int(plan.user_id),)).fetchone()
            if user is None:
                return JSONResponse({"error": "選択された社員が見つかりません。"}, status_code=404)
            report_row = conn.execute(
                "SELECT * FROM daily_reports WHERE user_id = ? AND target_date = ?",
                (int(plan.user_id), plan.target_date),
            ).fetchone()
            daily = DailyReportCreate.model_validate(load_report(conn, report_row)) if report_row and (
                report_row["report_status"] in ("saved", "submitted")
                or bool(report_row["reflection"])
                or conn.execute("SELECT COUNT(*) FROM report_items WHERE daily_report_id = ?", (report_row["id"],)).fetchone()[0] > 0
            ) else None
            user_name = str(user["name"])
        output = _make_workbook(plan, user_name, daily)
        filename = f"{plan.target_date[5:7]}{plan.target_date[8:10]}日報{re.sub(r'[<>:"|?*/\\\s]', '', user_name)}.xlsx"
        return _file_response(output, filename)
    except FileNotFoundError:
        return JSONResponse({"error": "Excel雛形が見つかりません。"}, status_code=500)
    except Exception:
        return JSONResponse({"error": "業務計画書Excelの作成に失敗しました。"}, status_code=500)


@router.get("/print/report", tags=["Excel出力"])
def export_saved_report(date_value: str = Query(..., alias="date"), user_id: int = Query(..., alias="userId", gt=0)):
    try:
        parsed = date.fromisoformat(date_value)
        if parsed.isoformat() != date_value:
            raise ValueError("invalid date")
    except ValueError:
        return JSONResponse({"error": "日付または社員の指定が正しくありません。"}, status_code=400)
    try:
        with closing(get_connection()) as conn:
            plan, daily, user_name = _get_print_data(conn, user_id, date_value)
            if user_name is None:
                return JSONResponse({"error": "指定した日付のデータが見つかりません。"}, status_code=404)
        output = _make_workbook(plan, user_name, daily)
        filename = f"{date_value[5:7]}{date_value[8:10]}日報{re.sub(r'[<>:"|?*/\\\s]', '', user_name)}.xlsx"
        return _file_response(output, filename)
    except FileNotFoundError:
        return JSONResponse({"error": "Excel雛形が見つかりません。"}, status_code=500)
    except Exception:
        return JSONResponse({"error": "日報・業務計画書Excelの作成に失敗しました。"}, status_code=500)
