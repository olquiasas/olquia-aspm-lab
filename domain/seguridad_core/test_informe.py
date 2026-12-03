from domain.aspm_core.informe import Caso, Hallazgo
from domain.seguridad_core.catalogo import plan
from domain.seguridad_core.informe import cobertura, informe_seguridad


def _h(titulo: str, sev: str, control: str | None) -> Hallazgo:
    return Hallazgo(titulo, sev, ["GET /"], "e", "r", "https://e.com", None, control)  # type: ignore[arg-type]


def test_cobertura_estados() -> None:
    casos = [
        Caso("TLS", ["a"], "paso", None, "CONF-TLS"),
        Caso("Cab", ["a"], "fallo", "Falta HSTS", "CONF-CABECERAS"),
        Caso("Cab2", ["a"], "paso", None, "CONF-CABECERAS"),
    ]
    estados = {c.id: (e, n) for c, e, n in cobertura(plan({"login", "formularios"}), casos)}
    assert estados["CONF-TLS"] == ("pasó", "")
    assert estados["CONF-CABECERAS"] == ("falló", "")
    assert estados["ATHZ-IDOR"] == ("no probado", "requiere una segunda cuenta de usuario")
    assert estados["INPV-XSS"] == (
        "no probado",
        "requiere prueba activa (desactivada en este proyecto)",
    )
    assert estados["CONF-CORS"] == ("no probado", "no ejecutado en esta auditoría")


def test_cobertura_activas_habilitadas_cambia_motivo() -> None:
    estados = {c.id: n for c, e, n in cobertura(plan({"formularios"}), [], activas=True)}
    assert estados["INPV-XSS"] == "prueba activa no ejecutada"


def test_cobertura_activa_ejecutada_pasa() -> None:
    from domain.aspm_core.informe import Caso

    casos = [Caso("XSS", ["a"], "paso", None, "INPV-XSS")]
    estados = {c.id: e for c, e, _ in cobertura(plan({"formularios"}), casos, activas=True)}
    assert estados["INPV-XSS"] == "pasó"


def test_informe_resumen_cobertura_y_remediacion_ordenado() -> None:
    hs = [
        _h("Falta Referrer-Policy", "baja", "CONF-CABECERAS"),
        _h("Repo .git", "alta", "CONF-RUTAS"),
    ]
    casos = [
        Caso("Cabeceras", ["a"], "fallo", hs[0].titulo, "CONF-CABECERAS"),
        Caso("Rutas", ["a"], "fallo", hs[1].titulo, "CONF-RUTAS"),
    ]
    md = informe_seguridad("https://e.com", {"login"}, hs, casos)
    assert md.startswith("# Informe de seguridad: https://e.com")
    assert "Características: login." in md
    assert "- Hallazgos: 2 (alta 1, media 0, baja 1)" in md
    assert (
        "| ATHZ-IDOR Acceso a datos de otro usuario (IDOR) | Autorización | activo | no probado |"
        in md
    )
    assert md.index("Repo .git") < md.index("Falta Referrer-Policy")  # alta primero
    assert "**Cómo corregir:** No desplegar .git" in md and "(WSTG-CONF-04)" in md
    assert "- [CONF-RUTAS] Rutas: fallo -> Repo .git" in md


def test_informe_sin_hallazgos_ni_caracteristicas_y_hallazgo_sin_control() -> None:
    md = informe_seguridad("https://e.com", set(), [], [])
    assert "ninguna declarada" in md and "Sin hallazgos." in md and "ATHZ-IDOR" not in md
    md = informe_seguridad("https://e.com", set(), [_h("Manual", "media", None)], [])
    assert "Manual" in md and "Cómo corregir" not in md


def test_control_usado_entra_aunque_no_se_declare() -> None:
    casos = [Caso("CSRF", ["a"], "paso", None, "SESS-CSRF")]
    assert "| SESS-CSRF" in informe_seguridad("https://e.com", set(), [], casos)
