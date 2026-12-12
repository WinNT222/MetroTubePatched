# Modern JS runtime for yt-dlp's bundled EJS support; no npm/node_modules in final image.
FROM node:24-bookworm-slim AS js
FROM python:3.12-slim-bookworm
ARG WITH_FFMPEG=1
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 PORT=8765
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates libstdc++6 libatomic1 \
    && if [ "$WITH_FFMPEG" = "1" ]; then apt-get install -y --no-install-recommends ffmpeg; fi \
    && rm -rf /var/lib/apt/lists/*
COPY --from=js /usr/local/bin/node /usr/local/bin/node
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && node --version && python -m yt_dlp --version \
    && useradd --system --uid 10001 --create-home metro && chown metro:metro /app
COPY --chown=metro:metro server.py railway_start.py demo.mp4 demo.jpg placeholder.jpg ./
USER 10001
EXPOSE 8765
CMD ["python", "railway_start.py"]
