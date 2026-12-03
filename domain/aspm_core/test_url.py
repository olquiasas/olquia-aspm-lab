import socket

import pytest

from domain.aspm_core.url import UrlRechazada, validar_url


@pytest.mark.parametrize(
    "url",
    [
        "ftp://example.com",
        "file:///etc/passwd",
        "example.com",
        "javascript:alert(1)",
        "http://127.0.0.1",
        "http://[::1]/",
        "http://0x7f000001",
        "http://10.0.0.5",
        "http://172.16.0.1",
        "http://192.168.1.1",
        "http://169.254.169.254/latest",
        "http://[fe80::1]",
        "http://224.0.0.1",
        "http://localhost:3000",
        "http://example.com:22",
        "http://user:pass@example.com",
    ],
)
def test_validar_url_rechaza(url: str) -> None:
    with pytest.raises(UrlRechazada):
        validar_url(url)


def test_validar_url_rechaza_dns_privado(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", ("10.1.2.3", 0))])
    with pytest.raises(UrlRechazada):
        validar_url("https://interno.example.com")


def test_validar_url_rechaza_dns_fallido(monkeypatch: pytest.MonkeyPatch) -> None:
    def falla(*a: object, **k: object) -> None:
        raise socket.gaierror("sin resolver")

    monkeypatch.setattr(socket, "getaddrinfo", falla)
    with pytest.raises(UrlRechazada):
        validar_url("https://no-existe.example.com")


def test_validar_url_acepta_publica(monkeypatch: pytest.MonkeyPatch) -> None:
    publica = [(0, 0, 0, "", ("93.184.216.34", 0))]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: publica)
    assert validar_url("https://example.com/login") == "https://example.com/login"


def test_validar_url_host_permitido_salta_chequeo_ip(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", ("172.18.0.9", 0))])
    assert (
        validar_url("http://aspm-buggy-app/", frozenset({"aspm-buggy-app"})) == "http://aspm-buggy-app/"
    )
    r = validar_url("http://ASPM-Buggy-App:3000/", frozenset({"aspm-buggy-app"}))
    assert r.endswith(":3000/")
