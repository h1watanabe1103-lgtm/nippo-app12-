# 社内日報・業務計画システム

社内の日報と業務計画書を入力・保存し、Excel形式で出力するWebアプリです。

## アプリの構成

- **Next.js**：日報アプリの画面と画面用API
- **FastAPI**：既存の日報・業務計画書API（移行検討中）
- **Django**：導入したばかりの状態。現在は単独で起動確認できるだけで、Next.jsやFastAPIとはまだ接続していません。

## Djangoの起動確認

Djangoを簡単に導入し、単独で起動できるようにしています。

プロジェクト直下でPowerShellを開き、次を実行します。

\`\`\`powershell
cd backend
py -m pip install -r requirements.txt
py manage.py check
py manage.py migrate
py manage.py runserver 8001
\`\`\`

ブラウザで http://127.0.0.1:8001/ を開き、「Django is running!」と表示されれば起動確認完了です。

Djangoは backend/django.sqlite3 を使用します。既存の日報データが入っている nippo.db とは別のDBです。

終了するときはPowerShellで Ctrl + C を押します。

## FastAPIバックエンド

既存のFastAPIは今までどおり使用できます。

backendフォルダで仮想環境を有効にして、次を実行します。

\`\`\`powershell
py -m uvicorn api.main:app --reload --port 8000
\`\`\`

Swagger UI： http://127.0.0.1:8000/docs

## Next.jsアプリ

プロジェクト直下で次を実行します。

\`\`\`powershell
npm ci
npm run dev
\`\`\`

ブラウザで http://localhost:3000/ を開きます。

## 注意点

- 現在のDjangoは導入確認用です。ログイン機能や日報APIはまだ実装していません。
- Django、FastAPI、Next.jsは現時点でそれぞれ独立して動作します。
- DjangoのDBと既存の日報DBは分離しています。
- 実際の社内データを使う前に、認証・アクセス制御・バックアップなどを整備してください。
