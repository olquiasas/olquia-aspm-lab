from datetime import UTC, datetime

from domain.seguridad_core.tls import InfoTls, evaluar_tls, leer_tls

AHORA = datetime(2026, 12, 3, tzinfo=UTC)
LEJOS = {"notAfter": "Jan  1 00:00:00 2028 GMT"}


def test_tls_ok() -> None:
    assert evaluar_tls("https://e.com", InfoTls("TLSv1.3", LEJOS, None), AHORA) == []


def test_tls_error() -> None:
    [h] = evaluar_tls("https://e.com", InfoTls(None, None, "certificate verify failed"), AHORA)
    assert h.titulo == "Certificado o conexión TLS inválidos" and h.severidad == "alta"


def test_tls_protocolo_obsoleto() -> None:
    h = evaluar_tls("https://e.com", InfoTls("TLSv1.1", LEJOS, None), AHORA)
    assert [x.titulo for x in h] == ["Protocolo TLS obsoleto"]


def test_tls_vencido_y_por_vencer() -> None:
    v = evaluar_tls(
        "https://e.com", InfoTls("TLSv1.3", {"notAfter": "Jan  1 00:00:00 2020 GMT"}, None), AHORA
    )
    assert [h.titulo for h in v] == ["Certificado TLS vencido"]
    p = evaluar_tls(
        "https://e.com", InfoTls("TLSv1.3", {"notAfter": "Dec 10 00:00:00 2026 GMT"}, None), AHORA
    )
    assert [(h.titulo, h.severidad) for h in p] == [("Certificado TLS por vencer", "media")]


def test_leer_tls_puerto_cerrado_devuelve_error() -> None:
    i = leer_tls("127.0.0.1", 1, timeout=1)
    assert i.version is None and i.cert is None and i.error
