#!/bin/bash
# Lanza Xvfb, Chromium, x11vnc, noVNC y el puente CDP. Si cualquiera muere,
# el contenedor termina (wait -n) y compose lo deja visible como caido.
set -euo pipefail

export DISPLAY=:99

Xvfb :99 -screen 0 1280x800x24 &
# Esperar al display antes de lanzar clientes X.
for _ in $(seq 50); do [ -e /tmp/.X11-unix/X99 ] && break; sleep 0.1; done

# --no-sandbox: el sandbox de Chromium no arranca bajo el seccomp por defecto de Docker.
# Decision del usuario (2026-10-20): la contencion la da el contenedor (ver docker-compose.yml).
# --test-type: oculta la barra de aviso de --no-sandbox, que le robaba alto a la vista y a las capturas.
chromium --no-sandbox --user-data-dir=/tmp/chrome --remote-debugging-port=9222 \
  --proxy-server=http://aspm-proxy:3128 --proxy-bypass-list='<-loopback>' \
  --force-webrtc-ip-handling-policy=disable_non_proxied_udp \
  --test-type --no-first-run --window-position=0,0 --window-size=1280,800 about:blank &

x11vnc -display :99 -forever -shared -nopw -localhost -rfbport 5900 &
websockify --web /usr/share/novnc 0.0.0.0:6080 127.0.0.1:5900 &
# Chromium solo escucha CDP en loopback: socat lo expone en la red aspm-internal.
socat TCP-LISTEN:9223,fork,reuseaddr TCP:127.0.0.1:9222 &

wait -n
