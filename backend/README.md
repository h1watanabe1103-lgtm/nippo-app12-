# FastAPIバックエンド

Next.jsとは別に、PythonのFastAPIで日報APIを動かすためのフォルダです。

## フォルダ構成

```text
nippo-app12-
├── backend
│   ├── .venv
│   ├── api
│   │   ├── __init__.py
│   │   └── main.py
│   ├── tests
│   ├── requirements.txt
│   ├── SELF_REVIEW.md
│   └── reset-db.ps1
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

FastAPIとNext.jsを停止してから、backendフォルダで次を実行します。

```powershell
.\reset-db.ps1
```

確認で `YES` と入力すると、プロジェクト直下の `nippo.db` とSQLiteの一時ファイルが削除されます。保存データは元に戻せないため、必要な場合は先にバックアップしてください。

## FastAPIを起動する

backendフォルダにいる状態で実行します。

```powershell
py -m uvicorn api.main:app --reload --port 8000
```

Swagger UI： http://127.0.0.1:8000/docs

## APIの入力チェック

Pydanticモデルで次の内容を確認します。

- 社員ID、日付、作業行、開始時刻、終了時刻、作業分類は必須です。
- 作業行は1件以上、最大64件です。
- 時刻は8:00～20:00の範囲です。
- 時刻は15分単位です。
- 開始時刻は終了時刻より前である必要があります。
- 作業時間同士の重なりは登録できません。
- 早出・残業・遅刻早退等の時間も0以上の15分単位です。

入力エラーの場合、FastAPIはHTTP 422を返します。

## Pythonでの時間計算

`calculate_summary` 関数で次を計算します。

- 作業時間計
- 早出・残業時間計
- 作業正味時間
- アイドル時間

## Swaggerでの確認順序

1. `POST /users` でテスト用社員を登録します。
2. 返された社員IDを使って `POST /reports` から日報を保存します。
3. `GET /reports/{report_id}` で保存した日報を取得します。
4. `GET /reports` で日報一覧を確認します。
5. `targetDate` と `userId` を指定すると、該当する日報を取得できます。

Next.js側のcamelCase（例：`userId`、`targetDate`、`startTime`）と、Python側のsnake_caseのどちらでもリクエストを受け取ります。

## テスト

backendフォルダで次を実行します。

```powershell
py -m unittest discover -s tests -v
```

入力チェック、時間計算、DB保存、取得、一覧API、HTTP 422の返却を確認します。

## DBについて

- DBファイルはプロジェクト直下の `nippo.db` です。
- Python標準の `sqlite3` を使用します。
- 初回起動時に11月版に合わせた6つのテーブルを作成します。
- SQLの値は文字列連結せず、`?` プレースホルダで渡します。
- Next.jsからブラウザ経由で呼び出せるよう、localhost:3000からのCORSを許可しています。

## Next.jsとの違い

- Next.js：通常は `http://localhost:3000` で起動します。
- FastAPI：backendフォルダから起動し、`http://127.0.0.1:8000` を使います。
- Swagger：FastAPIが自動生成する `http://127.0.0.1:8000/docs` です。

現在のリポジトリにはNext.js画面のソースファイルが含まれていません。そのため、画面のAPI呼び出し先をFastAPIへ変更する作業は、画面ソースを追加した後に行う必要があります。
