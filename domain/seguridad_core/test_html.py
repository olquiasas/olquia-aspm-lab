from domain.seguridad_core.html import analizar_html

LOGIN_OK = b"""<html><head><meta name="csrf-token" content="x"></head><body>
<form method="post" action="/login"><input name="u"><input type="password" name="p"></form>
<script src="/app.js"></script></body></html>"""


def test_pagina_segura_sin_hallazgos_y_detecta_login() -> None:
    res, car = analizar_html("https://e.com/", LOGIN_OK)
    assert car == {"login", "formularios"}
    assert set(res) == {"CLNT-SRI", "CONF-MIXTO", "SESS-CSRF", "ATHN-CANAL"}
    assert all(v == [] for v in res.values())


def test_login_por_http_es_alta() -> None:
    res, _ = analizar_html("http://e.com/", LOGIN_OK)
    [h] = res["ATHN-CANAL"]
    assert h.titulo == "Credenciales enviadas por HTTP" and h.severidad == "alta"
    assert "CONF-MIXTO" not in res  # solo aplica a paginas https


def test_login_https_que_envia_a_http() -> None:
    html = b'<form method="post" action="http://e.com/login"><input type="password"></form>'
    res, _ = analizar_html("https://e.com/", html)
    assert res["ATHN-CANAL"] and res["CONF-MIXTO"]


def test_post_sin_token_csrf() -> None:
    html = b'<form method="POST" action="/c"><input name="email"></form>'
    [h] = analizar_html("https://e.com/", html)[0]["SESS-CSRF"]
    assert h.titulo == "Formularios POST sin token anti-CSRF visible" and "1 de 1" in h.real


def test_post_con_token_oculto_ok_y_get_no_aplica() -> None:
    con = b'<form method="post"><input type="hidden" name="_csrf_token" value="z"></form>'
    assert analizar_html("https://e.com/", con)[0]["SESS-CSRF"] == []
    res, car = analizar_html("https://e.com/", b'<form method="get"><input name="q"></form>')
    assert "SESS-CSRF" not in res and car == {"formularios"}


def test_terceros_sin_sri_y_contenido_mixto() -> None:
    html = b"""<script src="https://cdn.otro.com/lib.js"></script>
    <link rel="stylesheet" href="https://cdn.otro.com/a.css" integrity="sha384-x">
    <script src="https://cdn.x.net/b.js"></script><img src="http://e.com/logo.png">"""
    res, car = analizar_html("https://e.com/", html)
    [sri] = res["CLNT-SRI"]
    assert "2 recursos" in sri.real and "cdn.otro.com" in sri.real and "cdn.x.net" in sri.real
    [mix] = res["CONF-MIXTO"]
    assert mix.severidad == "media" and "1 recursos" in mix.real
    assert car == set()


def test_html_vacio_o_roto_no_falla() -> None:
    res, car = analizar_html("https://e.com/", b"<<<\xff\xfe no es html")
    assert car == set() and res["CLNT-SRI"] == []
