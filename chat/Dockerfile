FROM python:3.14.10-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# /data holds the conversations (SQLite); the chat service mounts a volume there.
RUN useradd --create-home chat && mkdir /data && chown chat /data
COPY *.py ./
USER chat

# One image, two services: the MCP tool server (default) and the chat agent (see compose.yaml).
EXPOSE 8000
CMD ["python", "mcp_server.py"]
