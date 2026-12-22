# Pythonバックエンド

このフォルダには、導入確認用のDjangoと既存の日報API用のFastAPIがあります。

## Djangoの起動確認

Djangoは現在、単独で起動できるようにした導入段階です。ログイン機能や日報APIはまだありません。

backendフォルダで次を実行します。

\`\`\`powershell
py -m pip install -r requirements.txt
py manage.py check
py manage.py migrate
py manage.py runserver 8001
\`\`\`

ブラウザで http://127.0.0.1:8001/ を開き、「Django is running!」と表示されれば成功です。

Djangoは backend/django.sqlite3 を使用し、既存の nippo.db には接続しません。

## FastAPIの起動

FastAPIは既存の日報・業務計画書APIです。backendフォルダで次を実行します。

\`\`\`powershell
py -m uvicorn api.main:app --reload --port 8000
\`\`\`

Swagger UI： http://127.0.0.1:8000/docs

APIの仕様やテスト方法は、このREADMEの後半にあるFastAPIの説明を参照してください。
