from domain.seguridad_core.chequeos import (
    ORIGEN_PRUEBA,
    chequear_banner,
    chequear_cabeceras,
    chequear_cookies,
    chequear_cors,
    chequear_errores,
    chequear_https,
    chequear_ruta,
    chequear_sin_https,
)
from domain.seguridad_core.http import Respuesta

SEGURAS = {
    "strict-transport-security": "max-age=31536000",
    "content-security-policy": "default-src 'self'; frame-ancestors 'none'",
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer",
    "permissions-policy": "geolocation=()",
}


def test_cabeceras_seguras_sin_hallazgos() -> None:
    assert chequear_cabeceras("https://e.com", SEGURAS) == []


def test_cabeceras_faltantes_https() -> None:
    titulos = {h.titulo for h in chequear_cabeceras("https://e.com", {})}
    assert titulos == {
        "Falta HSTS",
        "Falta Content-Security-Policy",
        "Sin protección anti-clickjacking",
        "Falta X-Content-Type-Options: nosniff",
        "Falta Referrer-Policy",
        "Falta Permissions-Policy",
    }


def test_hsts_no_aplica_a_http() -> None:
    assert "Falta HSTS" not in {h.titulo for h in chequear_cabeceras("http://e.com", {})}


def test_csp_unsafe_inline_y_frame_ancestors_cubre_clickjacking() -> None:
    csp = "script-src 'unsafe-inline'; frame-ancestors 'self'"
    h = chequear_cabeceras("https://e.com", {**SEGURAS, "content-security-policy": csp})
    assert [x.titulo for x in h] == ["CSP permisiva (unsafe-inline)"]


def test_cookie_sin_flags_no_filtra_valor() -> None:
    [h] = chequear_cookies("https://e.com", ["sid=abc123SECRETO; Path=/"])
    assert h.titulo == "Cookie sid con flags de seguridad faltantes" and h.severidad == "media"
    assert "abc123SECRETO" not in repr(h)


def test_cookie_completa_y_sin_cookies() -> None:
    assert chequear_cookies("https://e.com", ["sid=x; Secure; HttpOnly; SameSite=Lax"]) == []
    assert chequear_cookies("https://e.com", []) == []


def test_cookie_solo_falta_samesite_es_baja() -> None:
    [h] = chequear_cookies("https://e.com", ["sid=x; Secure; HttpOnly"])
    assert h.severidad == "baja"


def test_banner_con_version() -> None:
    h = chequear_banner("https://e.com", {"server": "nginx/1.18.0", "x-powered-by": "PHP/8.1.2"})
    assert {x.titulo for x in h} == {
        "Versión expuesta en cabecera Server",
        "Versión expuesta en cabecera X-Powered-By",
    }
    assert chequear_banner("https://e.com", {"server": "nginx"}) == []


def resp(status: int, cuerpo: bytes, ctype: str) -> Respuesta:
    return Respuesta("https://e.com/x", status, {"content-type": ctype}, [], cuerpo, None)


def test_git_expuesto() -> None:
    r = resp(200, b"ref: refs/heads/main\n", "text/plain")
    h = chequear_ruta("https://e.com", "/.git/HEAD", r)
    assert h and h.titulo == "Repositorio .git expuesto" and h.severidad == "alta"


def test_env_expuesto_sin_copiar_secretos() -> None:
    h = chequear_ruta("https://e.com", "/.env", resp(200, b"DB_PASSWORD=hunter2\n", "text/plain"))
    assert h and h.titulo == "Archivo .env expuesto" and "hunter2" not in repr(h)


def test_spa_catch_all_no_es_hallazgo() -> None:
    spa = resp(200, b"<html><body>app</body></html>", "text/html")
    assert chequear_ruta("https://e.com", "/.env", spa) is None
    assert chequear_ruta("https://e.com", "/.git/HEAD", spa) is None


def test_listado_de_directorio() -> None:
    r = resp(200, b"<title>Index of /backup</title>", "text/html")
    h = chequear_ruta("https://e.com", "/backup/", r)
    assert h and h.titulo == "Listado de directorio habilitado en /backup/"
    assert h.severidad == "baja"


def test_404_no_es_hallazgo_salvo_security_txt() -> None:
    assert chequear_ruta("https://e.com", "/.env", resp(404, b"", "text/html")) is None
    sec = "/.well-known/security.txt"
    h = chequear_ruta("https://e.com", sec, resp(404, b"", "text/html"))
    assert h and h.titulo == "Falta security.txt"
    assert chequear_ruta("https://e.com", sec, resp(200, b"Contact: x", "text/plain")) is None


def test_https_redirige_ok_o_puerto_cerrado() -> None:
    r = Respuesta("http://e.com/", 301, {}, [], b"", "https://e.com/")
    assert chequear_https("http://e.com/", r) == []
    assert chequear_https("http://e.com/", None) == []


def test_http_sin_redireccion() -> None:
    [h] = chequear_https("http://e.com/", resp(200, b"hola", "text/html"))
    assert h.titulo == "HTTP no redirige a HTTPS" and h.severidad == "media"


def test_sitio_sin_https() -> None:
    assert chequear_sin_https("https://e.com/") == []
    [h] = chequear_sin_https("http://e.com/")
    assert h.severidad == "alta"


def test_cors_refleja_origen() -> None:
    cab = {"access-control-allow-origin": ORIGEN_PRUEBA, "access-control-allow-credentials": "true"}
    [h] = chequear_cors("https://e.com", cab)
    assert h.titulo == "CORS refleja cualquier origen con credenciales" and h.severidad == "alta"
    [h] = chequear_cors("https://e.com", {"access-control-allow-origin": ORIGEN_PRUEBA})
    assert h.severidad == "baja"


def test_cors_comodin_y_sin_cors() -> None:
    cab = {"access-control-allow-origin": "*", "access-control-allow-credentials": "true"}
    assert (
        chequear_cors("https://e.com", cab)[0].titulo == "CORS comodín combinado con credenciales"
    )
    assert chequear_cors("https://e.com", {"access-control-allow-origin": "*"}) == []
    assert chequear_cors("https://e.com", {}) == []


def test_errores_con_traza_sin_copiar_cuerpo() -> None:
    cuerpo = b'Traceback (most recent call last):\n  File "/srv/app.py", SECRETO_DB=1'
    [h] = chequear_errores("https://e.com/x", resp(500, cuerpo, "text/html"))
    assert h.titulo == "Error con detalle técnico expuesto" and "traza de Python" in h.real
    assert "SECRETO_DB" not in repr(h) and "/srv/app.py" not in repr(h)


def test_errores_firmas_varias() -> None:
    for cuerpo in (
        b"<b>Fatal error</b>: Uncaught x in /var/www/a.php on line <b>3</b>",
        b"SQLSTATE[42000]: Syntax error",
        b"<h1>Whitelabel Error Page</h1>",
        b"at Object.<anonymous> (/app/index.js:10:5)",
        b"at com.acme.Main.run(Main.java:42)",
    ):
        assert chequear_errores("https://e.com/x", resp(500, cuerpo, "text/html")), cuerpo


def test_error_generico_ok() -> None:
    assert (
        chequear_errores("https://e.com/x", resp(404, b"<h1>No encontrado</h1>", "text/html")) == []
    )
