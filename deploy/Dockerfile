FROM python:3.12-slim

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY ingestion/ ingestion/
COPY rag/ rag/
COPY normattiva_mcp/ normattiva_mcp/

ENV PROCESSED_DIR=/data/processed
ENV MCP_TRANSPORT=streamable-http
ENV MCP_HOST=0.0.0.0
ENV MCP_PORT=8000

EXPOSE 8000

CMD ["python", "-m", "normattiva_mcp.server", "--transport", "streamable-http", "--host", "0.0.0.0", "--port", "8000"]