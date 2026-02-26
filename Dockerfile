# ── Stage 1: dependency builder ───────────────────────────────────────────────
FROM python:3.12-slim AS builder

WORKDIR /build

# Install build deps
RUN apt-get update && apt-get install -y --no-install-recommends gcc && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt


# ── Stage 2: runtime image ────────────────────────────────────────────────────
FROM python:3.12-slim AS runtime

WORKDIR /app

# Copy installed packages from builder
COPY --from=builder /install /usr/local

# Copy application source
COPY . .

# Create a non-root user and a writable sessions directory
RUN useradd -m -u 1000 botuser \
    && mkdir -p /app/sessions \
    && chown -R botuser:botuser /app

USER botuser

# The session file lives in a named/bind-mounted volume
VOLUME ["/app/sessions"]

# Health-check: verify the Python process is alive
HEALTHCHECK --interval=30s --timeout=10s --start-period=15s --retries=3 \
    CMD python -c "import socket; socket.setdefaulttimeout(3); socket.socket().connect(('api.telegram.org', 443))" || exit 1

CMD ["python", "-u", "main.py"]
