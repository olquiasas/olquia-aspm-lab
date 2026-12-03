"""Informe de auditoria: resumen, cobertura por control, hallazgos con remediacion."""

from __future__ import annotations

from collections import Counter

from domain.aspm_core.informe import Caso, Hallazgo
from domain.seguridad_core.catalogo import Control, control, plan

_ORDEN = {"alta": 0, "media": 1, "baja": 2}


def cobertura(
    controles: list[Control], casos: list[Caso], activas: bool = False
) -> list[tuple[Control, str, str]]:
    """(control, estado, nota). estado: "falló", "pasó" o "no probado".
    activas: si el proyecto tiene habilitadas las pruebas activas."""
    out = []
    for c in controles:
        propios = [x for x in casos if x.control == c.id]
        if any(x.resultado == "fallo" for x in propios):
            out.append((c, "falló", ""))
        elif propios:
            out.append((c, "pasó", ""))
        elif c.modo == "activo" and c.dos_cuentas:
            out.append((c, "no probado", "requiere una segunda cuenta de usuario"))
        elif c.modo == "activo" and not activas:
            out.append((c, "no probado", "requiere prueba activa (desactivada en este proyecto)"))
        elif c.modo == "activo":
            out.append((c, "no probado", "prueba activa no ejecutada"))
        else:
            out.append((c, "no probado", "no ejecutado en esta auditoría"))
    return out


def informe_seguridad(
    url: str,
    caracteristicas: set[str],
    hallazgos: list[Hallazgo],
    casos: list[Caso],
    activas: bool = False,
) -> str:
    usados = {x.control for x in casos if x.control} | {h.control for h in hallazgos if h.control}
    filas = cobertura(plan(caracteristicas, usados), casos, activas)
    sev = Counter(h.severidad for h in hallazgos)
    est = Counter(e for _, e, _ in filas)
    activos = sum(
        1 for c, e, n in filas if e == "no probado" and c.modo == "activo" and not c.dos_cuentas
    )
    dos = sum(1 for c, e, _ in filas if e == "no probado" and c.dos_cuentas)
    out = [
        f"# Informe de seguridad: {url}",
        "",
        "Alcance: reconocimiento pasivo y no destructivo (OWASP WSTG). Características: "
        + (", ".join(sorted(caracteristicas)) or "ninguna declarada")
        + ".",
        "",
        "## Resumen",
        "",
        f"- Hallazgos: {len(hallazgos)} (alta {sev['alta']}, media {sev['media']}, "
        f"baja {sev['baja']})",
        f"- Controles: {est['pasó'] + est['falló']} de {len(filas)} probados "
        f"({est['pasó']} pasaron, {est['falló']} fallaron); {est['no probado']} pendientes, "
        f"{activos} de ellos requieren prueba activa"
        + (f" y {dos} una segunda cuenta de usuario" if dos else ""),
        "",
        "## Cobertura",
        "",
        "| Control | Categoría | Modo | Estado | Nota |",
        "|---|---|---|---|---|",
    ]
    out += [f"| {c.id} {c.titulo} | {c.categoria} | {c.modo} | {e} | {n} |" for c, e, n in filas]
    out += ["", f"## Hallazgos ({len(hallazgos)})", ""]
    if not hallazgos:
        out += ["Sin hallazgos.", ""]
    for h in sorted(hallazgos, key=lambda x: _ORDEN[x.severidad]):
        c = control(h.control) if h.control else None
        out += [f"### {h.titulo} (**{h.severidad}**)", ""]
        if c:
            out += [f"Control: {c.id} {c.titulo} ({c.wstg})", ""]
        out += [f"URL: {h.url}", "", "Pasos:"]
        out += [f"{i}. {p}" for i, p in enumerate(h.pasos, 1)]
        out += ["", f"- Esperado: {h.esperado}", f"- Real: {h.real}", ""]
        if c:
            out += [f"**Cómo corregir:** {c.remediacion}", ""]
        if h.captura:
            out += [f"![captura]({h.captura})", ""]
    out += [f"## Casos probados ({len(casos)})", ""]
    for x in casos:
        ref = f" -> {x.hallazgo}" if x.hallazgo else ""
        etiqueta = f"[{x.control}] " if x.control else ""
        out.append(f"- {etiqueta}{x.titulo}: {x.resultado}{ref}")
    return "\n".join(out) + "\n"
