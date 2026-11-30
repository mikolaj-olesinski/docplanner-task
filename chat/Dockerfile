FROM python:3.14.10-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# The conversations live in MySQL (CHAT_DB_URL), so the container keeps no state.
RUN useradd --create-home chat
COPY *.py ./
USER chat

# One image, two services: the MCP tool server (default) and the chat agent (see compose.yaml).
EXPOSE 8000
CMD ["python", "mcp_server.py"]
