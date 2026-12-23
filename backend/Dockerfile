FROM python:3.12-slim

# Pythonのログをすぐに表示し、不要な.pycファイルを作らない設定
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PYTHONPATH=/app/backend

WORKDIR /app

# 先にrequirementsをコピーして依存パッケージをインストール
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# FastAPIのコードとExcelテンプレートをコピー
COPY backend ./backend

EXPOSE 8000

# コンテナの外からアクセスできるように0.0.0.0で起動
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
