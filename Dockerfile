FROM python:3.12-slim

WORKDIR /app

COPY backend/pyproject.toml ./
COPY backend/alembic.ini ./
COPY backend/alembic ./alembic
COPY backend/src ./src

RUN pip install --no-cache-dir .

EXPOSE 8001

CMD ["sh", "-c", "alembic upgrade head && investment-market-data serve --host 0.0.0.0 --port ${PORT:-8001}"]
