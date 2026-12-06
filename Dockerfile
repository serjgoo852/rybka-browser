FROM python:3.12-slim-bookworm

ENV DEBIAN_FRONTEND=noninteractive

# Minimal remote browser: Chromium's headless shell keeps the browser engine
# and page interaction, but omits the full desktop browser UI.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       chromium-headless-shell \
       ca-certificates \
       fonts-liberation \
    && rm -rf /var/lib/apt/lists/* /usr/share/doc/* /usr/share/man/* /usr/share/locale/* \
    && if [ -d /usr/lib/chromium/locales ]; then \
         find /usr/lib/chromium/locales -mindepth 1 -maxdepth 1 ! -name 'en-US.pak' -exec rm -rf {} +; \
       fi \
    && test -x /usr/lib/chromium/chromium-headless-shell

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app

ENV RYBKA_PROFILE_DIR=/data/chromium-profile
ENV RYBKA_CHROMIUM_EXECUTABLE=/usr/lib/chromium/chromium-headless-shell
VOLUME ["/data"]
EXPOSE 8080
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
