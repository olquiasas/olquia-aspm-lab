import pytest

from domain.seguridad_core.catalogo import (
    CARACTERISTICAS,
    CONTROLES,
    control,
    plan,
    validar_caracteristicas,
)


def test_ids_unicos_y_requisitos_validos() -> None:
    ids = [c.id for c in CONTROLES]
    assert len(ids) == len(set(ids))
    assert all(c.requiere is None or c.requiere in CARACTERISTICAS for c in CONTROLES)
    assert all(c.remediacion and c.modo in ("pasivo", "activo") for c in CONTROLES)


def test_plan_base_sin_caracteristicas_no_incluye_login() -> None:
    ids = {c.id for c in plan(set())}
    assert "CONF-TLS" in ids and "ATHZ-IDOR" not in ids and "SESS-CSRF" not in ids


def test_plan_con_login_agrega_controles_de_autenticacion() -> None:
    ids = {c.id for c in plan({"login"})}
    assert {"ATHN-CANAL", "ATHN-BLOQUEO", "ATHZ-IDOR"} <= ids
    assert "BUSL-SUBIDA" not in ids


def test_plan_incluye_controles_usados_aunque_no_declarados() -> None:
    assert "SESS-CSRF" in {c.id for c in plan(set(), {"SESS-CSRF"})}


def test_validar_caracteristicas() -> None:
    assert validar_caracteristicas(["login", "api"]) == {"login", "api"}
    with pytest.raises(ValueError, match="desconocidas"):
        validar_caracteristicas(["login", "magia"])


def test_control_por_id() -> None:
    c = control("CONF-TLS")
    assert c is not None and c.wstg == "WSTG-CRYP-01"
    assert control("NO-EXISTE") is None
