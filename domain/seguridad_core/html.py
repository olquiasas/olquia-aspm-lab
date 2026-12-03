"""Analisis pasivo del HTML de la pagina principal (stdlib html.parser)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from domain.aspm_core.informe import Hallazgo

_TOKEN = re.compile(r"csrf|xsrf|token|authenticity|nonce|requestverification", re.I)


@dataclass
class _Form:
    metodo: str
    accion: str
    campos: list[tuple[str, str]] = field(default_factory=list)  # (type, name)


class _Parser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.forms: list[_Form] = []
        self.recursos: list[tuple[str, str, bool]] = []  # (tag, url, tiene_integrity)
        self.meta_token = False
        self._actual: _Form | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "form":
            self._actual = _Form(a.get("method", "get").lower(), a.get("action", ""))
            self.forms.append(self._actual)
        elif tag in ("input", "textarea", "select") and self._actual is not None:
            self._actual.campos.append((a.get("type", "text").lower(), a.get("name", "")))
        elif tag == "meta" and _TOKEN.search(a.get("name", "")):
            self.meta_token = True
        elif tag == "script" and a.get("src"):
            self.recursos.append(("script", a["src"], "integrity" in a))
        elif tag == "link" and "stylesheet" in a.get("rel", "").lower() and a.get("href"):
            self.recursos.append(("link", a["href"], "integrity" in a))
        elif tag in ("img", "iframe") and a.get("src"):
            self.recursos.append((tag, a["src"], True))  # SRI no aplica

    def handle_endtag(self, tag: str) -> None:
        if tag == "form":
            self._actual = None


def _h(url: str, titulo: str, sev: str, esperado: str, real: str) -> Hallazgo:
    pasos = [f"GET {url}", "Revisar el HTML de la página"]
    return Hallazgo(titulo, sev, pasos, esperado, real, url, None)  # type: ignore[arg-type]


# ponytail: solo ve los primeros MAX_BYTES de la pagina principal y HTML estatico (no lo
# que arma JavaScript). El recon con navegador cubre las SPA.
def analizar_html(url: str, cuerpo: bytes) -> tuple[dict[str, list[Hallazgo]], set[str]]:
    """Devuelve ({control: hallazgos} solo para controles aplicables, caracteristicas)."""
    p = _Parser()
    p.feed(cuerpo.decode("utf-8", "replace"))
    host = urlsplit(url).hostname
    https = url.startswith("https://")
    logins = [f for f in p.forms if any(t == "password" for t, _ in f.campos)]
    caracteristicas = ({"formularios"} if p.forms else set()) | ({"login"} if logins else set())
    out: dict[str, list[Hallazgo]] = {}

    terceros = [
        u
        for t, u, sri in p.recursos
        if t in ("script", "link") and not sri and urlsplit(urljoin(url, u)).hostname != host
    ]
    out["CLNT-SRI"] = (
        [
            _h(
                url,
                "Recursos de terceros sin integridad (SRI)",
                "baja",
                "integrity en scripts y estilos de otros dominios",
                f"{len(terceros)} recursos sin integrity de: "
                + ", ".join(sorted({urlsplit(urljoin(url, u)).hostname or "?" for u in terceros})),
            )
        ]
        if terceros
        else []
    )
    if https:
        mixtos = [u for _, u, _ in p.recursos if u.lower().startswith("http://")]
        mixtos += [f.accion for f in p.forms if f.accion.lower().startswith("http://")]
        out["CONF-MIXTO"] = (
            [
                _h(
                    url,
                    "Contenido mixto en página HTTPS",
                    "media",
                    "Todo por HTTPS",
                    f"{len(mixtos)} recursos o formularios por HTTP",
                )
            ]
            if mixtos
            else []
        )
    posts = [f for f in p.forms if f.metodo == "post"]
    if posts:
        sin = [
            f
            for f in posts
            if not p.meta_token and not any(t == "hidden" and _TOKEN.search(n) for t, n in f.campos)
        ]
        out["SESS-CSRF"] = (
            [
                _h(
                    url,
                    "Formularios POST sin token anti-CSRF visible",
                    "media",
                    "Token anti-CSRF en cada formulario que cambia estado",
                    f"{len(sin)} de {len(posts)} formularios POST sin token"
                    " (revisar si SameSite lo mitiga)",
                )
            ]
            if sin
            else []
        )
    if logins:
        inseguro = not https or any(urljoin(url, f.accion).startswith("http://") for f in logins)
        out["ATHN-CANAL"] = (
            [
                _h(
                    url,
                    "Credenciales enviadas por HTTP",
                    "alta",
                    "Login servido y enviado solo por HTTPS",
                    "El formulario con contraseña se sirve o se envía por HTTP",
                )
            ]
            if inseguro
            else []
        )
    return out, caracteristicas
