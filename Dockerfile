FROM python:3.12-slim-bookworm

ENV DEBIAN_FRONTEND=noninteractive

# Install Chromium and remove non-runtime payload in the same layer so the
# compressed image blob stays below Blitz/Cloudflare's 100 MB upload limit.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       chromium \
       ca-certificates \
       fonts-liberation \
       fonts-noto-color-emoji \
    && rm -rf /var/lib/apt/lists/* /usr/share/doc/* /usr/share/man/* /usr/share/locale/* \
    && if [ -d /usr/lib/chromium/locales ]; then \
         find /usr/lib/chromium/locales -mindepth 1 -maxdepth 1 ! -name 'en-US.pak' -exec rm -rf {} +; \
       fi

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app

ENV RYBKA_PROFILE_DIR=/data/chromium-profile
ENV RYBKA_CHROMIUM_EXECUTABLE=/usr/bin/chromium
VOLUME ["/data"]
EXPOSE 8080
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
