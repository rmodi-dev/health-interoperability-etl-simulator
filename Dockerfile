FROM python:3.12-slim

WORKDIR /app

RUN pip install --no-cache-dir uv

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY src/ ./src/
COPY Makefile ./

ENV PYTHONUNBUFFERED=1

CMD ["uv", "run", "uvicorn", "health_interop.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
