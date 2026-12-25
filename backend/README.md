# Pythonバックエンド

## Djangoの起動確認（基本導入）

Djangoは単独で起動確認できるようにした基本導入の状態です。ログイン機能や日報APIとの連携はまだ実装していません。

backendフォルダで次を実行します。

```powershell
py -m pip install -r requirements.txt
py manage.py check
py manage.py migrate
py manage.py runserver 8001
```

ブラウザで http://127.0.0.1:8001/ を開き、「Django is running!」と表示されれば起動確認完了です。

Djangoは `backend/django.sqlite3` を使用し、既存の `nippo.db` とは分離しています。

---

# FastAPIバックエンド

Next.js画面から呼び出すPython FastAPIのAPIを配置しています。日報・業務計画書・社員・作業分類・登録済み作業・Excel出力を担当します。SQLiteはNext.js画面と同じ `nippo.db` を使用します。

## フォルダ構成

```text
nippo-app12-
├── backend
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

## FastAPIを起動する

backendフォルダにいる状態で実行します。

```powershell
py -m uvicorn api.main:app --reload --port 8000
```

Swagger UI： http://127.0.0.1:8000/docs

## 業務計画書API

旧Next.js版と同じリクエスト・レスポンス形式で、業務計画書を保存・取得します。業務計画書は `daily_reports` と `plan_items` に保存します。

| Method | Path | 内容 |
|---|---|---|
| POST | `/plans` | 業務計画書を保存・更新 |
| GET | `/plans?date=YYYY-MM-DD&userId=1` | 指定した提出日・社員の計画書を取得 |
| POST | `/plans/export` | 雛形Excelへ値を反映してダウンロード |
| GET | `/plans?date=YYYY-MM-DD&userId=1&source=previous` | 提出日のカレンダー上の前日分を取得 |

GETのレスポンスは旧APIと同じく、`plan`、`sourceDate`、`targetDate`、`isPrevious` を返します。該当する計画書がない場合は `plan: null` です。日付または社員IDが指定されていない場合はHTTP 400を返します。

### 保存APIのリクエスト例

```json
{
  "targetDate": "2026-12-17",
  "userId": 1,
  "proposalCount": 2,
  "resultCheckCount": 1,
  "priorityResponse": "問い合わせ対応を優先する",
  "slots": {
    "1": [
      {
        "id": "row-morning-1",
        "category": "開発",
        "taskName": "APIの実装",
        "estimatedMinutes": 90,
        "deadline": "午前中",
        "remarks": "仕様を確認する"
      }
    ],
    "2": [
      {
        "id": "row-afternoon-1",
        "category": "テスト",
        "taskName": "動作確認",
        "estimatedMinutes": 60,
        "deadline": "15:00",
        "remarks": ""
      }
    ],
    "3": [
      {
        "id": "row-late-1",
        "category": "",
        "taskName": "",
        "estimatedMinutes": null,
        "deadline": "",
        "remarks": ""
      }
    ]
  }
}
```

`slots` は時間帯ごとの配列です。キーは `1:午前`、`2:午後（前半）`、`3:午後（後半）` で、各時間帯に最大6行まで登録できます。予定行には `id`、`category`、`taskName`、`estimatedMinutes`、`deadline`、`remarks` を指定します。すべて空の行はDBに保存しません。

作業分類は `開発`、`設計`、`調査`、`会議`、`レビュー`、`問い合わせ対応`、`その他` から選択します。作業名は200文字以内、優先対応は1,000文字以内、納期は100文字以内、備考は1,000文字以内です。入力エラーはHTTP 400と `errors` 配列で返します。

保存APIはHTTP 201と `message`、`reportId` を返します。同じ社員・提出日のレコードが既にある場合は、日報の所感や作業行を残したまま、KPIと業務計画書の予定だけを更新します。

### 前日分の複製

前日分の複製は専用のPOSTではなく、次のGETで行います。

```text
GET /plans?date=2026-12-17&userId=1&source=previous
```

この例では、同じ社員の2026-12-16の計画書を取得します。これは画面入力欄に読み込むための取得処理であり、2026-12-17のデータをDBへ保存する処理ではありません。内容を確認してから `POST /plans` を実行して保存します。土日を飛ばさず、カレンダー上の前日を取得します。



### Excel出力API

`POST /plans/export` に、業務計画書画面と同じJSON形式（`targetDate`、`userId`、`proposalCount`、`resultCheckCount`、`priorityResponse`、`slots`）を送信すると、Excelファイルを返します。

テンプレートは `backend/templates/print-template.xlsx` を読み込み、2枚目の「業務計画書」シートへ値だけを設定します。テンプレートのセル書式、罫線、結合、列幅などは変更しません。

| セル | 出力する値 |
|---|---|
| G3 | 提出日（YYYY年 M月 D日） |
| G4 | 社員名 |
| B5 | 提出日の翌営業日（業務予定日） |
| B7:B12、B14:B19、B21:B26 | 作業分類 |
| C7:C12、C14:C19、C21:C26 | 作業名 |
| D7:D12、D14:D19、D21:D26 | 所要時間（○時間○分） |
| F7:F12、F14:F19、F21:F26 | 納期 |
| G7:G12、G14:G19、G21:G26 | 備考 |
| D28 | 所要時間の合計 |

**予工数（E列）と完了有無（H列）は空欄**にします。テンプレート上の書式を残すため、セルの値だけを空にします。KPIは保存データとして受け取りますが、従来の業務計画書シートの出力項目には含まれていないため、このシートには書き込みません。

ファイル名は `MMDD業務計画書社員名.xlsx` です。APIはExcelファイルを直接返すため、Swagger UIでは `POST /plans/export` を開き、`Try it out` からJSONを送信して確認できます。

## 日報API

| Method | Path | 内容 |
|---|---|---|
| POST | `/users` | テスト用社員を登録 |
| POST | `/reports` | 日報を保存・更新 |
| GET | `/reports/{report_id}` | 日報をIDで取得 |
| GET | `/reports` | 日報一覧・社員や日付による絞り込み |

Next.js側のcamelCase（例：`userId`、`targetDate`、`startTime`）と、Python側のsnake_caseのどちらでもリクエストを受け付けます。

## 入力チェック

業務計画書APIでは次を確認します。

- 社員IDは1以上、対象日付は日付形式であること。
- 提案件数・結果確認件数は0以上の整数であること。
- 優先対応内容は1,000文字以内であること。
- 予定行は時間帯ごとに0～6件であること。
- 時間帯は1（午前）、2（午後前半）、3（午後後半）であること。
- 空行以外は作業分類と作業名が必須で、作業分類は旧画面の7分類から選択すること。
- 作業名は200文字以内、所要時間は0以上の整数、納期は100文字以内、備考は1,000文字以内であること。

日報APIでは、作業行の件数、時刻、15分単位、作業時間の重複などを確認します。入力エラーの場合、FastAPIはHTTP 422を返します。

## Pythonコードの読み方

Pythonに慣れていない場合は、まず `api/main.py` を次の順番で読むと分かりやすいです。

1. **データベース**：SQLiteへ接続し、テーブルを作成する部分です。
2. **時刻の計算**：時刻を分に変えたり、作業時間を合計したりします。
3. **入力データのチェック**：Pydanticで、画面から届いた値を確認します。
4. **業務計画書の入力チェック**：日付、件数、作業名、所要時間などを確認します。
5. **データの変換**：SQLiteのデータを画面へ返す形にします。
6. **日報API・業務計画書API**：画面から呼び出される処理です。

処理はできるだけ上から追えるように、通常の `if` 文と `for` 文を使っています。繰り返し処理を短く書く内包表記や、名前のない関数を作る `lambda` は使わず、処理の途中の値が分かるようにしています。

なお、`@app.get` や `@app.post` はFastAPIのURL設定、`@field_validator` や `@model_validator` はPydanticの入力チェックに必要な書き方です。Python独自の特殊な計算ではなく、利用しているライブラリの機能です。

## テスト

backendフォルダで次を実行します。

```powershell
py -m unittest discover -s tests -v
```

業務計画書APIの保存・更新・取得・前日分取得・入力エラーは `tests/test_plan_api.py` で確認します。Excel出力と固定セル、予工数・完了有無の空欄、書式保持は `tests/test_plan_export.py` で確認します。

## DBについて

- DBファイルはプロジェクト直下の `nippo.db` です。
- Python標準の `sqlite3` を使用します。
- 初回起動時に必要な6つのテーブルを作成します。
- SQLの値は文字列連結せず、`?` プレースホルダで渡します。
- localhost:3000からAPIを呼び出せるようにCORSを許可しています。

DBを空にする場合は、FastAPIとNext.jsを停止してから次を実行します。

```powershell
.\reset-db.ps1
```

確認で `YES` と入力すると、プロジェクト直下の `nippo.db` とSQLiteの一時ファイルが削除されます。保存データは元に戻せないため、必要な場合は先にバックアップしてください。

## Next.jsとの違い

- Next.js：通常は `http://localhost:3000` で起動します。
- FastAPI：backendフォルダから起動し、`http://127.0.0.1:8000` を使います。
- Swagger：FastAPIが自動生成する `http://127.0.0.1:8000/docs` です。

Next.js画面は `NEXT_PUBLIC_FASTAPI_URL` を接続先として使用します。Docker Compose内のNext.jsサーバーからFastAPIへアクセスするときは `FASTAPI_INTERNAL_URL=http://api:8000` を使用します。Djangoは基本導入のみで、日報APIとは接続していません。

## 月次集計

指定した月の全社員の日報作業行を、社員別・作業分類別に集計してExcelに出力します。

| Method | Path | 内容 |
|---|---|---|
| GET | `/reports/monthly-summary/export?month=2026-11` | 指定月の月次集計Excelを出力 |

集計の仕様は次のとおりです。

- 対象は指定月の `daily_reports` に紐づく `report_items` の作業行です。
- 作業時間は「終了時刻 - 開始時刻」の分数で計算します。
- 社員別・作業分類別に合計します。
- 早出・残業・遅刻早退の別項目や、業務計画書の予定時間は含めません。
- Excelには「社員・分類別」と「社員別」の2シートを作成します。

集計時はSQLで月内の作業明細を取得し、pandasの `groupby` で合計します。同じ条件のSQL（`SUM`・`GROUP BY`）も実行し、両方の集計結果が一致することを確認してからExcelを作成します。一致しない場合は出力を中止します。

### 画面から出力する方法

1. FastAPIを起動します（backendフォルダで実行）。

```powershell
py -m uvicorn api.main:app --reload --port 8000
```

2. Next.jsを起動して、日報一覧画面を開きます。
3. 「月次集計」で対象月を選び、「月次集計を出力」を押します。

FastAPIの接続先を変更する場合は、Next.jsの環境変数 `NEXT_PUBLIC_FASTAPI_URL` にURLを設定します。未設定の場合は `http://127.0.0.1:8000` を使用します。

### テスト

backendフォルダで実行します。

```powershell
py -m pytest tests/test_monthly_summary.py -v
```
