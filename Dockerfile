FROM python:3.11-slim

COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

COPY neuroroute ./neuroroute
COPY benchmark ./benchmark
COPY dashboard ./dashboard
COPY .streamlit ./.streamlit
COPY scripts ./scripts
RUN uv sync --frozen --no-dev

EXPOSE 8000 8501 8765
CMD ["uvicorn", "neuroroute.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
