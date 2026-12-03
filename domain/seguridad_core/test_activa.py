from domain.seguridad_core.activa import (
    SONDA_REFLEJO,
    evaluar_bloqueo,
    evaluar_enumeracion,
    evaluar_error_sql,
    evaluar_reflejo,
    evaluar_sesion,
)

U = "https://e.com/buscar"


def test_reflejo_sin_codificar_es_xss() -> None:
    cuerpo = f"<p>No hay resultados para {SONDA_REFLEJO}</p>".encode()
    [h] = evaluar_reflejo(U, "q", cuerpo, "text/html")
    assert h.titulo.startswith("Posible XSS reflejado") and h.severidad == "alta"


def test_reflejo_codificado_o_json_no_es_hallazgo() -> None:
    codificado = b"<p>No hay resultados para &lt;zqSeGuRiDaD7x&gt;</p>"
    assert evaluar_reflejo(U, "q", codificado, "text/html") == []
    assert evaluar_reflejo(U, "q", SONDA_REFLEJO.encode(), "application/json") == []
    assert evaluar_reflejo(U, "q", b"<p>nada</p>", "text/html") == []


def test_error_sql() -> None:
    [h] = evaluar_error_sql(U, "id", b"You have an error in your SQL syntax near ''")
    assert h.titulo.startswith("Posible inyección SQL")
    assert evaluar_error_sql(U, "id", b"Sin resultados") == []


def test_enumeracion() -> None:
    assert evaluar_enumeracion(U, b"ok", b"ok", 200, 200) == []
    [h] = evaluar_enumeracion(U, b"Clave incorrecta", b"Usuario no existe", 200, 200)
    assert h.titulo == "Enumeración de usuarios en el login"
    assert evaluar_enumeracion(U, b"x", b"x", 200, 403)  # difiere el status


def test_bloqueo() -> None:
    assert evaluar_bloqueo(U, 5, bloqueado=True) == []
    [h] = evaluar_bloqueo(U, 5, bloqueado=False)
    assert h.titulo == "Sin límite de intentos de login" and "5" in h.real


def test_sesion_fijacion_y_logout() -> None:
    assert evaluar_sesion(U, "abc", "def", invalida_al_salir=True) == []
    titulos = {h.titulo for h in evaluar_sesion(U, "abc", "abc", invalida_al_salir=False)}
    assert titulos == {"Posible fijación de sesión", "La sesión no se invalida al cerrar sesión"}


def test_sesion_sin_id_previo_no_marca_fijacion() -> None:
    assert evaluar_sesion(U, "", "def", invalida_al_salir=True) == []
