import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

from domain.aspm_core.url import UrlRechazada
from domain.seguridad_core.http import ErrorRed, obtener, obtener_siguiendo

HOSTS = frozenset({"127.0.0.1"})


class _H(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        p = self.path
        if p == "/ok":
            self.send_response(200)
            self.send_header("Strict-Transport-Security", "max-age=1")
            self.send_header("Set-Cookie", "a=1")
            self.send_header("Set-Cookie", "b=2")
            self.end_headers()
            self.wfile.write(b"hola")
        elif p == "/r":
            self.send_response(302)
            self.send_header("Location", "/otro")
            self.end_headers()
        elif p == "/otro":
            self.send_response(200)
            self.end_headers()
        elif p == "/meta":
            self.send_response(302)
            self.send_header("Location", "http://169.254.169.254/")
            self.end_headers()
        elif p == "/grande":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"x" * 200_000)
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, *a: Any) -> None:
        pass


@pytest.fixture
def servidor() -> Iterator[str]:
    s = ThreadingHTTPServer(("127.0.0.1", 0), _H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_address[1]}"
    s.shutdown()
    s.server_close()


def test_obtener_lee_cabeceras_y_cookies(servidor: str) -> None:
    r = obtener(servidor + "/ok", HOSTS)
    assert r.status == 200 and r.cuerpo == b"hola"
    assert r.cabeceras["strict-transport-security"] == "max-age=1"
    assert len(r.set_cookies) == 2 and "set-cookie" not in r.cabeceras


def test_obtener_no_sigue_redirect(servidor: str) -> None:
    r = obtener(servidor + "/r", HOSTS)
    assert r.status == 302 and r.ubicacion == servidor + "/otro"


def test_obtener_devuelve_404(servidor: str) -> None:
    assert obtener(servidor + "/nada", HOSTS).status == 404


def test_loopback_sin_allowlist_rechazado(servidor: str) -> None:
    with pytest.raises(UrlRechazada):
        obtener(servidor + "/ok")


def test_siguiendo_revalida_cada_salto(servidor: str) -> None:
    with pytest.raises(UrlRechazada):
        obtener_siguiendo(servidor + "/meta", HOSTS)


def test_siguiendo_llega_al_final(servidor: str) -> None:
    assert obtener_siguiendo(servidor + "/r", HOSTS).status == 200


def test_cuerpo_se_corta(servidor: str) -> None:
    assert len(obtener(servidor + "/grande", HOSTS, max_bytes=1000).cuerpo) == 1000


def test_error_de_red() -> None:
    with pytest.raises(ErrorRed):
        obtener("http://127.0.0.1:1/", HOSTS, timeout=1)
