# FastAPIバックエンド（Swagger確認用）

このフォルダはNext.jsとは分けて、PythonのFastAPIを起動するためのものです。

## フォルダ構成

```text
nippo-app12-
├── backend
│   ├── .venv
│   ├── api
│   │   ├── __init__.py
│   │   └── main.py
│   └── requirements.txt
└── nippo.db
```

## 初回セットアップ（Windows PowerShell）

プロジェクト直下から実行します。

```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
py -m pip install -r requirements.txt
```

## DBを空にする場合

既存のDBデータを削除して最初から始める場合は、FastAPIとNext.jsを停止してから、backendフォルダで次を実行します。

```powershell
.\reset-db.ps1
```

確認メッセージが出たら `YES` と入力します。プロジェクト直下の `nippo.db` とSQLiteの一時ファイルを削除します。データは元に戻せないため、必要な場合は先にバックアップしてください。

## FastAPIの起動

backendフォルダにいる状態で実行します。

```powershell
py -m uvicorn api.main:app --reload --port 8000
```

Swagger UI： http://127.0.0.1:8000/docs

## 確認手順

1. `POST /users` でテスト用社員を登録します。返ってきた `id` を控えます。
2. `POST /reports` で日報を保存します。`user_id` には上で取得したIDを入力します。
3. 保存結果の `report_id` を使って `GET /reports/{report_id}` を実行します。
4. `GET /reports` で一覧を確認します。
5. `GET /reports` の `target_date` と `user_id` に値を指定すると絞り込みできます。

## DBについて

- DBの場所はプロジェクト直下の `nippo.db` です。
- 初回起動時に、11月版のテーブル構造に合わせた6テーブルを作成します。
- SQLの値は文字列連結せず、`?` プレースホルダで渡しています。
- DBはPython標準の `sqlite3` で操作します。SQLiteを別途インストールする必要はありません。

## Next.jsとの違い

- Next.js：通常は `http://localhost:3000` で起動します。
- FastAPI：backendフォルダから起動し、`http://127.0.0.1:8000` を使います。
- Swagger：FastAPIが自動生成する `http://127.0.0.1:8000/docs` です。
