import pytest

from domain.aspm_core.informe import Caso, Hallazgo, informe_markdown


def test_caso_fallido_sin_hallazgo_invalido() -> None:
    with pytest.raises(ValueError):
        Caso("login", ["abrir"], "fallo", None)


def test_informe_markdown() -> None:
    h = Hallazgo(
        "Email inválido aceptado",
        "alta",
        ["abrir /signup", "email 'x'"],
        "error de validación",
        "cuenta creada",
        "https://e.com/signup",
        "aspm/1/h1.png",
    )
    md = informe_markdown("https://e.com", [h], [Caso("signup", ["..."], "fallo", h.titulo)])
    assert md.startswith("# Informe: https://e.com")
    assert "## Hallazgos (1)" in md and "**alta**" in md and "![captura](aspm/1/h1.png)" in md
    assert "## Casos probados (1)" in md and "fallo" in md


def test_informe_sin_captura_ni_hallazgos() -> None:
    h = Hallazgo("t", "baja", ["p"], "e", "r", "u", None)
    md = informe_markdown("https://e.com", [h], [Caso("ok", ["p"], "paso", None)])
    assert "![captura]" not in md
    assert "Sin hallazgos" in informe_markdown("https://e.com", [], [])


def test_enums_invalidos() -> None:
    with pytest.raises(ValueError):
        Hallazgo("t", "critica", ["p"], "e", "r", "u", None)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        Caso("c", ["p"], "otro", None)  # type: ignore[arg-type]


def test_informe_titulo_personalizado() -> None:
    md = informe_markdown("https://e.com", [], [], titulo="Informe de seguridad")
    assert md.startswith("# Informe de seguridad: https://e.com")
