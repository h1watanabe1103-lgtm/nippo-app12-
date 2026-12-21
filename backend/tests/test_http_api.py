from fastapi.testclient import TestClient

from api import main


# FastAPIのTestClientで、日報を保存してから取得できるか確認する
def test_daily_report_api_save_and_get(tmp_path, monkeypatch):
    # テストごとに別のDBを使う
    test_db = tmp_path / "test.db"
    monkeypatch.setattr(main, "DB_PATH", test_db)

    with TestClient(main.app) as client:
        # テスト用の社員を登録する
        user_response = client.post(
            "/users",
            json={"name": "APIテスト社員"},
        )
        assert user_response.status_code == 201

        user_id = user_response.json()["id"]

        # 日報を保存する
        save_response = client.post(
            "/reports",
            json={
                "userId": user_id,
                "targetDate": "2026-12-16",
                "reflection": "保存と取得のテスト",
                "items": [
                    {
                        "startTime": "09:00",
                        "endTime": "10:00",
                        "category": "開発",
                        "content": "APIのテスト",
                    }
                ],
            },
        )
        assert save_response.status_code == 201

        report_id = save_response.json()["reportId"]

        # 保存した日報を取得する
        get_response = client.get(f"/reports/{report_id}")
        assert get_response.status_code == 200

        report = get_response.json()["report"]
        assert report["reflection"] == "保存と取得のテスト"
        assert report["items"][0]["startTime"] == "09:00"
        assert report["items"][0]["endTime"] == "10:00"
