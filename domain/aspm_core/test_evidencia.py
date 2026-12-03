import base64

from domain.aspm_core.evidencia import extraer_imagen, siguiente_numero
from domain.aspm_core.url import parsear_hosts


def test_extraer_imagen() -> None:
    img = {"type": "image", "base64": base64.b64encode(b"PNG").decode(), "mime_type": "image/png"}
    assert extraer_imagen([{"type": "text", "text": "x"}, img]) == (b"PNG", "image/png")


def test_extraer_imagen_none() -> None:
    assert extraer_imagen([{"type": "text", "text": "x"}]) is None
    assert extraer_imagen("texto") is None
    assert extraer_imagen([{"type": "image", "base64": "!!no-b64"}]) is None


def test_siguiente_numero() -> None:
    assert siguiente_numero([]) == 1
    assert siguiente_numero(["q/a/1.json", "q/a/1.png", "q/a/3.json"]) == 4


def test_parsear_hosts() -> None:
    assert parsear_hosts("") == frozenset()
    assert parsear_hosts(" a, b ,,") == frozenset({"a", "b"})
