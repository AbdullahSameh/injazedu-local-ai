# One image, two entrypoints: app.main (FastAPI) and app.workers.main (Dramatiq).
FROM python:3.12-slim

RUN pip install --no-cache-dir uv

WORKDIR /app

COPY pyproject.toml .python-version ./
RUN uv sync --no-dev --no-install-project

COPY . .
RUN uv sync --no-dev

# CM-M2 (D-CM-53): a new volume takes its owner from here. The panel writes to it, as this user in
# production (apps/ai-control/Dockerfile.prod); `ai-media` reads and removes.
RUN install -d -o 10001 -g 10001 -m 0750 /uploads

ENV PATH="/app/.venv/bin:$PATH"

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
