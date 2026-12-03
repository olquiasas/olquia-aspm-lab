# Navegador aislado del agente de seguridad: Chromium + Xvfb, visible por noVNC y
# controlable por CDP. Sale a internet solo via aspm-proxy.
FROM debian:bookworm-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        chromium xvfb x11vnc novnc websockify socat fonts-noto fonts-noto-color-emoji procps \
    && rm -rf /var/lib/apt/lists/*

RUN useradd --create-home --shell /bin/bash aspm
COPY docker/aspm-browser/entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod 0755 /usr/local/bin/entrypoint.sh

USER aspm
WORKDIR /home/aspm
EXPOSE 6080 9223
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
