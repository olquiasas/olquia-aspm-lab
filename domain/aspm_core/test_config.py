import json
from pathlib import Path

import pytest

from domain.aspm_core import config
from domain.aspm_core.config import generar_config, slug_test


def test_generar_config(tmp_path: Path) -> None:
    p = generar_config("https://example.com", tmp_path, "aspm-browser", 9223)
    s = p.read_text()
    assert p == tmp_path / "e2e.config.ts"
    assert 'url: "https://example.com"' in s
    assert "connect:" in s and "lookup('aspm-browser')" in s and ":9223" in s
    assert "satisfies E2EConfig" in s


def test_generar_config_escapa_comillas(tmp_path: Path) -> None:
    s = generar_config("https://e.com/?q=a'b", tmp_path, "h", 1).read_text()
    assert 'url: "https://e.com/?q=a\'b"' in s


@pytest.mark.parametrize("n", ["../x", "a b", "", "A", "x" * 65, "-x"])
def test_slug_test_rechaza(n: str) -> None:
    with pytest.raises(ValueError):
        slug_test(n)


def test_slug_test_acepta() -> None:
    assert slug_test("login-ok") == "login-ok"


def test_acceso(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    archivo = tmp_path / "acceso.json"
    monkeypatch.setattr(config, "ARCHIVO_ACCESO", archivo)
    assert config.usuario_acceso() is None
    s = generar_config("https://e.com", tmp_path, "h", 1).read_text()
    assert "credentials: { app:" in s and json.dumps(str(archivo)) in s
    config.escribir_acceso("user@e.com", "secreto1")
    assert config.usuario_acceso() == "user@e.com"
    assert archivo.stat().st_mode & 0o777 == 0o600
    config.escribir_acceso("otro", "secreto2")  # reescribe
    assert json.loads(archivo.read_text())["clave"] == "secreto2"
    config.borrar_acceso()
    assert config.usuario_acceso() is None
