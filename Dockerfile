FROM python:3.12-slim

WORKDIR /app

RUN pip install --no-cache-dir mcp requests

COPY canary_console_mcp.py .

ENV CANARY_DOMAIN=""
ENV CANARY_AUTH_TOKEN=""

CMD ["python", "canary_console_mcp.py"]
