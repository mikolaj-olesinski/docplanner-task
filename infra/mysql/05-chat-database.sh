#!/bin/sh

# The chat service keeps its conversations, LangGraph checkpoints and rate limit counters in its own database,
# so the listings data and the chat state have separate credentials. The chat service creates its tables itself.
chat_password=$(printf '%s' "$CHAT_DB_PASSWORD" | sed "s/'/''/g")

MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql --user=root <<SQL
SET SESSION sql_mode = 'NO_BACKSLASH_ESCAPES';
CREATE DATABASE IF NOT EXISTS chat CHARACTER SET utf8mb4;
CREATE USER IF NOT EXISTS 'chat'@'%' IDENTIFIED BY '$chat_password';
GRANT ALL PRIVILEGES ON chat.* TO 'chat'@'%';
SQL
