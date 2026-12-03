"""Modelo del informe de seguridad y su render a Markdown."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Hallazgo:
    titulo: str
    severidad: Literal["alta", "media", "baja"]
    pasos: list[str]
    esperado: str
    real: str
    url: str
    captura: str | None
    control: str | None = None  # id del catalogo de seguridad, si aplica

    def __post_init__(self) -> None:
        if self.severidad not in ("alta", "media", "baja"):
            raise ValueError("severidad debe ser alta, media o baja")


@dataclass(frozen=True)
class Caso:
    titulo: str
    pasos: list[str]
    resultado: Literal["paso", "fallo"]
    hallazgo: str | None
    control: str | None = None

    def __post_init__(self) -> None:
        if self.resultado not in ("paso", "fallo"):
            raise ValueError("resultado debe ser 'paso' o 'fallo'")
        if self.resultado == "fallo" and self.hallazgo is None:
            raise ValueError("Un caso fallido debe referenciar un hallazgo")


def informe_markdown(
    url: str, hallazgos: list[Hallazgo], casos: list[Caso], titulo: str = "Informe"
) -> str:
    out = [f"# {titulo}: {url}", "", f"## Hallazgos ({len(hallazgos)})", ""]
    if not hallazgos:
        out += ["Sin hallazgos.", ""]
    for h in hallazgos:
        out += [f"### {h.titulo} (**{h.severidad}**)", "", f"URL: {h.url}", "", "Pasos:"]
        out += [f"{i}. {p}" for i, p in enumerate(h.pasos, 1)]
        out += ["", f"- Esperado: {h.esperado}", f"- Real: {h.real}", ""]
        if h.captura:
            out += [f"![captura]({h.captura})", ""]
    out += [f"## Casos probados ({len(casos)})", ""]
    for c in casos:
        ref = f" -> {c.hallazgo}" if c.hallazgo else ""
        out.append(f"- {c.titulo}: {c.resultado}{ref}")
    return "\n".join(out) + "\n"
