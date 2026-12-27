FROM python:3.12-slim
WORKDIR /srv
COPY requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock
COPY backend backend
COPY mcp_server mcp_server
COPY data data
COPY migrations migrations
COPY alembic.ini .
CMD ["uvicorn","backend.app.main:app","--host","0.0.0.0","--port","8100"]
