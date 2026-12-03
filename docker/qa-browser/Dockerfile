# Navegador aislado del agente QA: Chromium + Xvfb, visible por noVNC y
# controlable por CDP. Sale a internet solo via qa-proxy.
FROM debian:bookworm-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        chromium xvfb x11vnc novnc websockify socat fonts-noto fonts-noto-color-emoji procps \
    && rm -rf /var/lib/apt/lists/*

RUN useradd --create-home --shell /bin/bash qa
COPY docker/qa-browser/entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod 0755 /usr/local/bin/entrypoint.sh

USER qa
WORKDIR /home/qa
EXPOSE 6080 9223
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
