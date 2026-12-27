FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONUTF8=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# ffmpeg converts audio; deno lets yt-dlp pass YouTube's JS challenges;
# Noto CJK draws Japanese, Chinese and Korean titles on the cards.
ARG DENO_VERSION=2.9.7
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg curl unzip ca-certificates fonts-noto-cjk \
    && curl -fsSL -o /tmp/deno.zip \
       "https://github.com/denoland/deno/releases/download/v${DENO_VERSION}/deno-$(uname -m)-unknown-linux-gnu.zip" \
    && unzip /tmp/deno.zip -d /usr/local/bin \
    && rm -rf /tmp/deno.zip /var/lib/apt/lists/*

WORKDIR /app
RUN python -m venv /opt/ynison && /opt/ynison/bin/pip install --no-cache-dir 'yandex-music[ynison]==3.3.1' && /opt/ynison/bin/python -c 'from yandex_music.ynison import YnisonClient'
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY musicbot ./musicbot
COPY get_vk_token.py .

# The web server listens on all interfaces inside the container; Caddy in front of it does HTTPS.
ENV DATA_DIR=/data \
    WEB_HOST=0.0.0.0 \
    WEB_PORT=8080 \
    TUNNEL=none
VOLUME /data

CMD ["python", "-m", "musicbot"]
