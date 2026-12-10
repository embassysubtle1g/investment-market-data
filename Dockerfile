FROM python:3.12-slim

WORKDIR /app

COPY backend/pyproject.toml ./
COPY backend/src ./src

RUN pip install --no-cache-dir .

EXPOSE 8001

CMD ["sh", "-c", "python3 -c \"import os; from sqlalchemy import create_engine; from investment_market_data.env import load_dotenv_if_present; from investment_market_data.models import MarketDataBase; load_dotenv_if_present(); MarketDataBase.metadata.create_all(create_engine(os.environ['DATABASE_URL']))\" && investment-market-data serve --host 0.0.0.0 --port ${PORT:-8001}"]
