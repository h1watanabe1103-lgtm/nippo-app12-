# 社内日報・業務計画システム

社内の日報と業務計画書を入力・保存し、Excel形式で出力するWebアプリです。  
画面はNext.js・TypeScriptで構成し、日報・業務計画書・社員管理・作業分類・登録済み作業・Excel出力のAPI処理はPython FastAPIに統一しています。


## Docker Composeで起動する方法

Docker Desktopをインストールして起動した状態で、プロジェクトの一番上のフォルダ（`compose.yaml` がある場所）から実行します。

### 初回起動

```powershell
docker compose up --build
```

Next.jsとFastAPIのDockerイメージを作成し、2つのコンテナをまとめて起動します。APIの起動確認が終わってからNext.jsが起動します。

### ブラウザで確認

- Next.js画面：http://localhost:3000
- FastAPIのSwagger UI：http://localhost:8000/docs

### 2回目以降の起動・停止

```powershell
docker compose up
```

停止するときは、起動中のターミナルで `Ctrl + C` を押した後、次を実行します。

```powershell
docker compose down
```

### データベースについて

Docker Composeでは、Next.jsとFastAPIが同じ `/data/nippo.db` を使用します。データは `nippo_data` という名前付きボリュームに保存されるため、`docker compose down` でコンテナを削除しても残ります。

**注意：** `docker compose down -v` を実行すると、保存した日報などのデータも削除されます。データを消してよい場合以外は、`-v` を付けないでください。

FastAPIの接続先は、ブラウザからアクセスできるように初期設定で `http://127.0.0.1:8000` にしています。変更する場合は `.env` の `NEXT_PUBLIC_FASTAPI_URL` を設定し、イメージを再ビルドしてください。この値はNext.jsのビルド時に画面へ反映されます。

## アプリの構成

- **Next.js画面**：`app` フォルダに画面があります。ブラウザからFastAPIへ直接リクエストします。
- **Python FastAPI**：`backend` フォルダにあります。日報・業務計画書・社員・作業分類・登録済み作業・Excel出力を担当します。Swagger UIは `http://localhost:8000/docs` です。
- **Next.jsの旧 `/api/*` ルート**：移行前のコードとして残していますが、現在の画面操作では使用しません。
- **Django**：基本導入のみです。単独で起動確認できますが、Next.jsやFastAPIとはまだ接続していません。
- **データベース**：Next.jsとFastAPIはプロジェクト直下の `nippo.db` を使用します。Djangoは `backend/django.sqlite3` を使用します。

## Djangoの起動確認（基本導入）

Djangoは簡単な導入のみ行っています。backendフォルダで次を実行すると、単独で起動確認できます。

```powershell
py -m pip install -r requirements.txt
py manage.py check
py manage.py migrate
py manage.py runserver 8001
```

ブラウザで http://127.0.0.1:8001/ を開き、「Django is running!」と表示されれば完了です。

Djangoは `backend/django.sqlite3` を使用します。既存の日報データベースとは別です。ログイン機能や日報APIとの連携はまだ実装していません。

## FastAPIバックエンド（SwaggerでのAPI確認）

Next.jsとは分けて、PythonのFastAPIで日報APIと業務計画書APIを起動できます。業務計画書の保存・取得・前日分の読み込みはSwagger UIから確認できます。

### 初回セットアップ（Windows PowerShell）

プロジェクト直下で次を実行します。

```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
py -m pip install -r requirements.txt
```

### FastAPIの起動

backendフォルダにいる状態で実行します。

```powershell
py -m uvicorn api.main:app --reload --port 8000
```

Swagger UI： http://127.0.0.1:8000/docs

### 業務計画書API

| Method | Path | 内容 |
|---|---|---|
| POST | `/plans` | 業務計画書を保存・更新 |
| GET | `/plans?date=2026-12-17&userId=1` | 指定した提出日・社員の計画書を取得 |
| GET | `/plans?date=2026-12-17&userId=1&source=previous` | カレンダー上の前日分を取得 |

従来の画面と同じく、予定は `slots` の `1:午前`、`2:午後（前半）`、`3:午後（後半）` に分けて扱います。各時間帯は最大6行です。前日分のGETは複製元データを画面に読み込むだけで、DBには保存しません。内容を確認してから `POST /plans` で保存します。Excel出力は `POST /plans/export` で行い、`backend/templates/print-template.xlsx` の業務計画書シートへ値だけを書き込みます。予工数と完了有無は空欄のままです。

### 日報API

1. `POST /users` でテスト用社員を登録します。
2. 返された社員IDを使って `POST /reports` から日報を保存します。
3. `GET /reports/{report_id}` で保存した日報を取得します。
4. `GET /reports` で日報一覧を確認します。日付（`targetDate`）や社員ID（`userId`）で絞り込めます。

### FastAPIのDBについて

- FastAPIはPython標準の `sqlite3` を使用します。
- DBファイルはプロジェクト直下の `nippo.db` です。
- 日報と業務計画書は既存の `daily_reports`、`report_items`、`plan_items` テーブルを使用します。
- SQLの値は文字列連結せず、`?` プレースホルダで渡します。
- DBを空にする場合はFastAPIとNext.jsを停止し、backendフォルダで `./reset-db.ps1` を実行します。確認で `YES` と入力するとDBとSQLiteの一時ファイルが削除されます。

詳しいリクエスト例と入力条件は `backend/README.md` を確認してください。

---

## 1. 起動に必要なもの

初めてセットアップするPCでは、次のソフトウェアを用意してください。

| 必要なもの | 用途 | 必要なバージョン・備考 |
|---|---|---|
| Node.js | Next.jsの画面を動かすために必要 | **20.9.0以上**。LTS版を推奨 |
| npm | 必要なプログラムをインストールするために使用 | Node.jsと一緒にインストールされます |
| Python | API処理を動かすために必要 | **3.12以上**を推奨 |
| Git | GitHubからソースコードを取得するために使用 | ZIPで取得する場合は不要 |
| Webブラウザ | アプリを表示するために使用 | Google Chrome、Microsoft Edgeなど |

**SQLiteやMySQLを別途インストールする必要はありません。**  
Next.js側では `sql.js` を使用します。FastAPIとDjango側はPython標準のSQLite機能を使用します。Djangoは別のDBファイルを使用します。

また、アプリの起動だけであれば、Visual Studio CodeやMicrosoft Excelも必須ではありません。Excelファイルを開いて内容を確認する場合は、Excelなどの対応ソフトを使用してください。

## 2. 初めて起動する場合（Windows 10 / 11）

以下はWindowsのPowerShellを使う手順です。上から順番に進めてください。

### 手順1. Node.jsをインストールする

1. [Node.js公式ダウンロードページ](https://nodejs.org/ja/download)を開きます。
2. **LTS版**をダウンロードします。
3. ダウンロードしたインストーラーを起動し、基本的には初期設定のままインストールします。
4. インストールが完了したら、PowerShellをいったん閉じて、もう一度開きます。

インストールできたか確認するため、次の2つのコマンドを1行ずつ実行します。

```powershell
node -v
npm -v
```

Node.jsのバージョンが `v20.9.0` 以上、npmのバージョンが表示されれば問題ありません。

**「node は認識されていません」などと表示された場合：**  
Node.jsのインストールが完了しているか確認し、PowerShellを開き直してください。それでも解決しない場合は、Node.jsを再インストールしてください。

### 手順2. Gitをインストールする

Gitが既にインストールされている場合、この手順は不要です。

1. [Git for Windows公式ページ](https://git-scm.com/install/windows)を開きます。
2. Git for Windowsをダウンロードしてインストールします。
3. インストール完了後、PowerShellを開き直します。

次のコマンドを実行します。

```powershell
git --version
```

Gitのバージョンが表示されれば問題ありません。

### 手順3. GitHubからアプリをPCにダウンロードする

PowerShellで次のコマンドを1行ずつ実行します。

```powershell
cd $HOME
git clone https://github.com/h1watanabe1103-lgtm/nippo-app12-.git
cd nippo-app12-
```

これで、ユーザーフォルダの中に `nippo-app12-` というフォルダが作成され、そのフォルダに移動します。

**GitをインストールせずにZIPで取得する場合：**

1. [nippo-appのGitHubページ](https://github.com/h1watanabe1103-lgtm/nippo-app12-)を開きます。
2. 緑色の「Code」ボタンを押し、「Download ZIP」を選択します。
3. ZIPファイルをダウンロードして展開します。
4. 展開した `nippo-app12--main` フォルダを開き、そのフォルダ内でPowerShell（またはターミナル）を開きます。

ZIPで取得した場合も、以降の手順は同じです。

### 手順4. 正しいフォルダにいることを確認する

PowerShellで次のコマンドを実行します。

```powershell
Test-Path .\package.json
Test-Path .\package-lock.json
```

どちらも `True` と表示されれば正しいフォルダにいます。

`False` と表示された場合は、`package.json` がある `nippo-app`（ZIPの場合は `nippo-app12--main`）フォルダに移動してください。**この確認をせずに次へ進まないでください。**

### 手順5. 必要なプログラムをインストールする

次のコマンドを実行します。

```powershell
npm ci
```

アプリの動作に必要なライブラリがインストールされます。初回はダウンロードに時間がかかる場合があります。

このプロジェクトには `package-lock.json` があるため、初回セットアップでは `npm install` ではなく **`npm ci`** を使用してください。

インストール中にエラーが発生した場合は、まず手順4のフォルダ確認と、手順1のNode.js・npmのバージョン確認を行ってください。

### 手順6. FastAPIとNext.jsを起動する

現在のAPI処理はPythonのFastAPIで行うため、ターミナルを2つ使用します。

**ターミナル1：FastAPI**

プロジェクト直下から実行します。

```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
py -m pip install -r requirements.txt
py -m uvicorn api.main:app --reload --port 8000
```

Swagger UI：http://127.0.0.1:8000/docs

**ターミナル2：Next.js**

別のPowerShellを開き、プロジェクト直下で実行します。

```powershell
npm run dev
```

しばらく待つと、PowerShellに次のようなURLが表示されます。

```text
http://localhost:3000
```

Google ChromeやMicrosoft Edgeなどのブラウザを開き、表示されたURLにアクセスしてください。日報・業務計画システムのトップ画面が表示されれば起動完了です。

※ 3000番ポートがすでに使用されている場合は、`http://localhost:3001` など別のURLが表示されることがあります。その場合は、PowerShellに表示されたURLを開いてください。

### 手順7. アプリを終了する

アプリを終了するときは、起動中のPowerShell画面を選択して、次のキーを押します。

```text
Ctrl + C
```

確認メッセージが表示された場合は、必要に応じて `Y` を入力してEnterキーを押してください。

## 3. 2回目以降の起動方法

初回セットアップが完了していれば、毎回ライブラリをインストールする必要はありません。FastAPIとNext.jsをそれぞれ別のPowerShellで起動します。

**ターミナル1：FastAPI**

```powershell
cd "$HOME\nippo-app12-\backend"
.\.venv\Scripts\Activate.ps1
py -m uvicorn api.main:app --reload --port 8000
```

**ターミナル2：Next.js**

```powershell
cd "$HOME\nippo-app12-"
npm run dev
```

ブラウザで [http://localhost:3000](http://localhost:3000) を開きます。

ZIPでダウンロードした場合は、実際に展開したフォルダの場所に合わせて `cd` のパスを変更してください。

## 4. 本番用ビルドの確認方法

開発用サーバーを終了してから、次のコマンドを順番に実行します。

```powershell
npm run build
npm run start
```

ビルドが完了したら、PowerShellに表示されたURL（通常は [http://localhost:3000](http://localhost:3000)）をブラウザで開きます。

確認が終わったら、開発用サーバーと同じく `Ctrl + C` で終了します。

## 5. 起動時によくある問題

| 表示・症状 | 確認・対処方法 |
|---|---|
| `node` または `npm` が認識されない | Node.jsをインストールし、PowerShellを開き直してください。 |
| `git` が認識されない | Git for Windowsをインストールし、PowerShellを開き直してください。ZIPで取得する方法もあります。 |
| `package.json` が見つからない | プロジェクトの一番上のフォルダに移動してからコマンドを実行してください。 |
| `npm ci` でエラーになる | Node.jsが20.9.0以上か、ネットワークに接続できているかを確認してください。 |
| `localhost:3000` が開けない | PowerShellにエラーが出ていないか確認し、表示されたURLを開いてください。 |
| 画面が表示されない・ライブラリ関連のエラーが出る | `Ctrl + C` で停止し、プロジェクトのフォルダで `npm ci` を実行してから、再度 `npm run dev` を実行してください。 |

## 6. データベースについて

- データベースファイルは、プロジェクト直下の `nippo.db` です。
- 画面からのデータ取得・保存はFastAPIがPython標準の `sqlite3` を使用して行います。Next.jsの旧APIルートは移行前のコードとして残っていますが、現在の画面操作では使用しません。
- 初回起動時に必要なテーブルを作成します。社員名は画面の「名前の設定・管理」から登録します。
- GitHubから取得した時点で `nippo.db` が含まれている場合は、そのファイルのデータを読み込んで使用します。
- アプリに入力したデータは、起動しているPCの `nippo.db` に保存されます。別のPCへ自動で同期される仕組みではありません。
- `nippo.db` を削除すると、保存済みの日報・業務計画書などのデータが失われる可能性があります。更新や実験を行う前にバックアップしてください。

**データを空の状態から使いたい場合：**

アプリを終了してから、プロジェクトフォルダ内の `nippo.db` を別の名前に変更します。例えば、次のコマンドを実行します。

```powershell
Rename-Item .\nippo.db nippo-backup.db
```

その後、再度 `npm run dev` でアプリを起動すると、新しいデータベースが作成されます。社員名はトップ画面の「名前の設定・管理」から登録してください。

元のデータに戻す場合は、アプリを終了し、新しく作成された `nippo.db` を別名に変更または削除してから、バックアップした `nippo-backup.db` を `nippo.db` に戻してください。

**注意：** 日報などを入力すると `nippo.db` が更新されます。Gitの変更一覧に `nippo.db` が表示されても、データの内容を確認せずにコミット・Pushしないでください。

## 7. 画面と主な機能

### 7-1. 日報・業務計画書一覧画面（トップ画面）

URL：`/`

- 登録済みの社員名から利用者を選択します。
- 「名前の設定・管理」から、社員名の追加・変更ができます。
- 選択した社員の日報・業務計画書を日付の新しい順に確認できます。
- 日報・業務計画書が保存済みか、未作成かを確認できます。
- 対象日の入力画面を開いて、保存済みデータを編集できます。
- 保存済みの日報を複製して、別の日付の日報を作成できます。
- 対象日の「2シートをExcel出力」から、日報と業務計画書を1つのExcelファイルに出力できます。

### 7-2. 名前の設定・管理画面

URL：`/users`

- 社員名を新規登録できます（最大50文字）。
- 登録済みの社員名を変更できます。
- 名前を変更しても社員IDは変わらないため、既存の日報・業務計画書との紐づけは維持されます。
- 記録の紐づけを壊さないよう、画面から社員を削除する機能は設けていません。

### 7-3. 作業日報入力画面

URL：`/reports/new`

- 登録済みの社員名と対象日を指定します。
- 作業ごとに開始時刻、終了時刻、作業分類、作業内容を入力します。
- 成果物、完了状況、問題点と対策を記録できます。
- 作業時間や空き時間などを集計して表示します。
- 遅刻・早退などの時間と、一日の反省・所感を入力できます。
- 入力内容を保存し、後から編集できます。

### 7-4. 業務計画書入力画面

URL：`/plans`

- 登録済みの社員名と対象日を指定します。
- KPI（提案件数、結果確認件数、優先して対応する内容）を入力できます。
- 午前、午後前半、午後後半の3つの時間帯に分けて予定を登録できます。
- 各予定に作業分類、作業名、見積時間、期限、備考を入力できます。
- 入力内容を保存し、後から編集できます。

### 7-5. Excel出力

- 一覧画面から対象日を選んで、作業日報と業務計画書を1つのExcelファイルに出力できます。
- 出力には `public/templates/print-template.xlsx` の原紙テンプレートを使用します。
- ファイル名は「月日＋日報＋氏名.xlsx」の形式です（例：`1126日報山田太郎.xlsx`）。
- 片方の書類だけが保存されている場合も、原紙に合わせて2シート構成で出力します。

## 8. 現在の制限・注意事項

- 名前の設定は利用者を登録・選択するための機能であり、ログイン認証ではありません。社員名を選択するだけでは、他の利用者によるデータの閲覧・編集を防げません。
- 実際の社員情報や業務上の機密情報を入力する前に、ログイン認証・社員ごとのアクセス制御・サーバー側のデータベース運用を整備してください。
- 現在のデータ保存方式は、アプリを実行する環境のローカルファイルを使用します。複数人が同時に利用する本番環境では、データベースの配置・永続化・バックアップ方法を別途検討する必要があります。

## 9. 今後の課題

1. **ログイン認証・権限管理**
   - 社員番号や会社アカウントによるログイン機能を追加する。
   - 一般社員、管理者などの役割に応じて、閲覧・編集できるデータを制限する。

2. **データベースの運用方法**
   - 複数人が同時に利用する環境に適したデータベース構成を検討する。
   - 定期バックアップ、復元手順、データ移行方法を整備する。
   - 本番環境でデータが確実に保存される構成にする。

3. **セキュリティ・運用面の強化**
   - 入力値やAPIへのアクセス権限を確認する。
   - 操作履歴やエラー記録など、管理・調査に必要な仕組みを追加する。
   - 実データを使った運用開始前に、個人情報や機密情報の取り扱いを確認する。

4. **テストの拡充**
   - 入力・保存・編集・Excel出力までの動作確認を増やす。
   - Playwrightなどを利用して、ブラウザ上の操作を自動テストできるようにする。

5. **画面・操作性の改善**
   - PCとスマートフォンの両方で、入力・確認しやすい表示に調整する。
   - エラー表示や保存結果を分かりやすくする。

## 10. 主な技術

- Next.js
- React
- TypeScript
- sql.js（Next.js側のSQLite接続）
- Python標準 sqlite3（FastAPI側のSQLite接続）
- ExcelJS
- Tailwind CSS

## 月次集計

日報一覧画面に「月次集計」を追加しました。対象月を選び、「月次集計を出力」を押すと、全社員の作業時間をExcelに出力します。

- 「社員・分類別」シート：社員名、作業分類、合計作業時間、合計分
- 「社員別」シート：社員名、合計作業時間、合計分

日報一覧・入力画面からの月次集計を含むAPI処理はFastAPI側で実行します。Docker Composeを使う場合はNext.jsとFastAPIがまとめて起動します。

```powershell
cd backend
py -m uvicorn api.main:app --reload --port 8000
```

集計対象は指定月の日報作業行です。作業時間は開始時刻から終了時刻までの分数で計算し、早出・残業などの別項目は含めません。pandasの集計結果とSQLの `SUM`・`GROUP BY` の結果を照合してからExcelを作成します。
