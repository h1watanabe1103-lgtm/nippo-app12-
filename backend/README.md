
プロジェクト直下から実行します。

cd backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
py -m pip install -r requirements.txt


## FastAPIの起動

backendフォルダにいる状態で実行します。

py -m uvicorn api.main:app --reload --port 8000

Swagger UI： http://127.0.0.1:8000/docs

## Next.jsとの違い

- Next.js：通常は `http://localhost:3000` で起動します。
- FastAPI：backendフォルダから起動し、`http://127.0.0.1:8000` を使います。
- Swagger：FastAPIが自動生成する `http://127.0.0.1:8000/docs` です。
