FROM python:3.12-slim
WORKDIR /project
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
# Download the embedding model now, so the app wakes up faster later
RUN python -c "import app.cabinet" && useradd app && chown -R app data
USER app
CMD ["sh", "-c", "exec python -m uvicorn app.server:app --host 0.0.0.0 --port ${PORT:-8020} --no-access-log"]
