FROM python:3.12-slim-bookworm

ENV DEBIAN_FRONTEND=noninteractive

# Install only the system Chromium browser and its runtime dependencies.
# The previous Playwright base image contained a 774 MB layer that Blitz's
# registry rejected with HTTP 413.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       chromium \
       ca-certificates \
       fonts-liberation \
       fonts-noto-color-emoji \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app

ENV RYBKA_PROFILE_DIR=/data/chromium-profile
ENV RYBKA_CHROMIUM_EXECUTABLE=/usr/bin/chromium
VOLUME ["/data"]
EXPOSE 8080
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
