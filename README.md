# 社内日報・業務計画システム

社内の日報と業務計画書を入力・保存し、Excel形式で出力するためのWebアプリです。  
Next.js、TypeScript、better-sqlite3（SQLite）、ExcelJSを使用しています。

## FastAPIバックエンド（SwaggerでのAPI確認）

Next.jsとは別に、PythonのFastAPIで日報APIを起動できます。APIの保存・取得・一覧表示はSwagger UIから確認できます。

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

Swagger UIは次のURLで開きます。

http://127.0.0.1:8000/docs

### Swaggerでの確認順序

1. `POST /users` でテスト用社員を登録します。
2. 返された社員IDを使って `POST /reports` から日報を保存します。
3. `GET /reports/{report_id}` で保存した日報を取得します。
4. `GET /reports` で日報一覧を確認します。
5. 一覧APIは日付（`target_date`）または社員ID（`user_id`）で絞り込めます。

### DBについて

- FastAPIはPython標準の `sqlite3` を使用します。
- DBファイルはプロジェクト直下の `nippo.db` です。
- 初回起動時に、11月版に合わせた6つのテーブルを作成します。
- SQLに値を渡すときは文字列連結せず、`?` プレースホルダを使用します。
- DBを空にする場合は、FastAPIとNext.jsを停止し、backendフォルダで `.\reset-db.ps1` を実行します。確認で `YES` と入力するとDBとSQLiteの一時ファイルが削除されます。

## 1. 起動に必要なもの

初めてセットアップするPCでは、次のソフトウェアを用意してください。

| 必要なもの | 用途 | 必要なバージョン・備考 |
|---|---|---|
| Node.js | Next.jsアプリを動かすために必要 | **20.9.0以上**。LTS版を推奨 |
| npm | 必要なプログラムをインストールするために使用 | Node.jsと一緒にインストールされます |
| Python | FastAPIバックエンドを動かす場合に必要 | Python 3.10以上を推奨 |
| Git | GitHubからソースコードを取得するために使用 | ZIPで取得する場合は不要 |
| Webブラウザ | アプリとSwaggerを表示するために使用 | Google Chrome、Microsoft Edgeなど |

Node.js側のSQLite接続には `better-sqlite3` を使用します。FastAPI側はPython標準の `sqlite3` を使用します。SQLiteサーバーを別途起動する必要はありません。

また、アプリの起動だけであれば、Visual Studio CodeやMicrosoft Excelも必須ではありません。Excelファイルを開いて内容を確認する場合は、Excelなどの対応ソフトを使用してください。

## 2. 初めて起動する場合（Windows 10 / 11）

以下はWindowsのPowerShellを使う手順です。上から順番に進めてください。

### 手順1. Node.jsをインストールする

[Node.js公式ダウンロードページ](https://nodejs.org/ja/download)を開き、LTS版をインストールします。

インストール後、PowerShellを開き直して次を実行します。

```powershell
node -v
npm -v
```

Node.jsのバージョンが `v20.9.0` 以上であれば問題ありません。

### 手順2. Gitをインストールする

[Git for Windows公式ページ](https://git-scm.com/install/windows)からGitをインストールします。既にインストールされている場合は不要です。

```powershell
git --version
```

### 手順3. GitHubからアプリをPCにダウンロードする

PowerShellで次を実行します。

```powershell
cd $HOME
git clone https://github.com/h1watanabe1103-lgtm/nippo-app12-.git
cd nippo-app12-
```

ZIPで取得する場合は、[nippo-app12-のGitHubページ](https://github.com/h1watanabe1103-lgtm/nippo-app12-)を開き、「Code」から「Download ZIP」を選択して展開します。

### 手順4. 正しいフォルダにいることを確認する

```powershell
Test-Path .\package.json
Test-Path .\package-lock.json
```

どちらも `True` と表示されれば正しいフォルダにいます。

### 手順5. 必要なプログラムをインストールする

```powershell
npm ci
```

### 手順6. アプリを起動する

```powershell
npm run dev
```

ブラウザで http://localhost:3000 を開きます。

### 手順7. アプリを終了する

起動中のPowerShellで `Ctrl + C` を押します。

## 3. 2回目以降の起動方法

```powershell
cd "$HOME\nippo-app12-"
npm run dev
```

## 4. 本番用ビルドの確認方法

開発用サーバーを終了してから実行します。

```powershell
npm run build
npm run start
```

## 5. 起動時によくある問題

| 表示・症状 | 確認・対処方法 |
|---|---|
| `node` または `npm` が認識されない | Node.jsをインストールし、PowerShellを開き直してください。 |
| `git` が認識されない | Git for Windowsをインストールしてください。ZIPで取得する方法もあります。 |
| `package.json` が見つからない | プロジェクトの一番上のフォルダに移動してからコマンドを実行してください。 |
| `npm ci` でエラーになる | Node.jsのバージョンとネットワーク接続を確認してください。 |
| `localhost:3000` が開けない | PowerShellにエラーが出ていないか確認し、表示されたURLを開いてください。 |
| Swaggerが開けない | backendフォルダでFastAPIを起動しているか確認してください。 |

## 6. データベースについて

- データベースファイルは、プロジェクト直下の `nippo.db` です。
- Next.js側は `better-sqlite3`、FastAPI側はPython標準の `sqlite3` でSQLiteに接続します。
- FastAPIの初回起動時に、11月版に合わせた6つのテーブルを作成します。
- FastAPIのSQLでは、値を文字列連結せず `?` プレースホルダで渡します。
- アプリに入力したデータは、起動しているPCの `nippo.db` に保存されます。別のPCへ自動で同期される仕組みではありません。
- DBを空にする場合は、FastAPIとNext.jsを停止し、`backend` フォルダで `.\reset-db.ps1` を実行します。確認で `YES` と入力するとDBと一時ファイルが削除されます。

## 7. 主な画面・機能

### 日報・業務計画書一覧画面

- 登録済みの社員を選択し、日報と業務計画書の履歴を確認します。
- 保存済みデータを開いて編集できます。
- 対象日のデータをExcelで出力できます。

### 名前の設定・管理画面

- 社員名を登録・変更できます。
- 名前を変更しても社員IDは変わらないため、既存データとの紐づけは維持されます。

### 作業日報入力画面

- 作業時間、作業分類、作業内容、成果物、所感などを入力できます。
- 入力内容を保存し、後から編集できます。

### 業務計画書入力画面

- 日付を指定し、業務予定や見積時間、期限、備考などを入力できます。

### Excel出力

- 日報と業務計画書を原紙テンプレートに合わせて出力します。

## 8. 注意事項

- 社員名の選択機能はログイン認証ではありません。
- 実際の社員情報や機密情報を扱う前に、認証とアクセス制御を整備してください。
- 複数人が同時に利用する場合は、DBの配置・永続化・バックアップ方法を別途検討してください。

## 9. 主な技術

- Next.js
- React
- TypeScript
- better-sqlite3
- Python / FastAPI
- SQLite
- ExcelJS
- Tailwind CSS
