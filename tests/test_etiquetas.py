"""Etiquetas PDF con código de barras."""
from io import BytesIO

from pypdf import PdfReader


def _producto(cliente, headers, nombre="Café", **extra):
    datos = {
        "nombre": nombre,
        "descripcion": "Molido oscuro",
        "categoria": "Abarrotes",
        "precio": "95.00",
        "stock": 10,
        **extra,
    }
    r = cliente.post("/productos/", json=datos, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _pdf(cliente, headers, payload):
    r = cliente.post("/etiquetas/generar", json=payload, headers=headers)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("application/pdf")
    return PdfReader(BytesIO(r.content))


def _paginas(cliente, headers, producto_id, cantidad):
    lector = _pdf(cliente, headers, {
        "modo": "productos",
        "producto_ids": [producto_id],
        "cantidades": {str(producto_id): cantidad},
    })
    return len(lector.pages)


def test_una_etiqueta_genera_una_pagina(cliente_api, auth_admin):
    p = _producto(cliente_api, auth_admin.headers)
    assert _paginas(cliente_api, auth_admin.headers, p["id"], 1) == 1


def test_veinticuatro_etiquetas_caben_en_una_hoja(cliente_api, auth_admin):
    p = _producto(cliente_api, auth_admin.headers)
    assert _paginas(cliente_api, auth_admin.headers, p["id"], 24) == 1


def test_veinticinco_etiquetas_usan_dos_hojas(cliente_api, auth_admin):
    p = _producto(cliente_api, auth_admin.headers)
    assert _paginas(cliente_api, auth_admin.headers, p["id"], 25) == 2


def test_producto_sin_codigo_recibe_codigo_interno(cliente_api, auth_admin):
    p = _producto(cliente_api, auth_admin.headers)
    assert p["codigo_barras"] is None

    _pdf(cliente_api, auth_admin.headers, {
        "modo": "productos",
        "producto_ids": [p["id"]],
        "cantidades": {},
    })

    productos = cliente_api.get("/productos/", headers=auth_admin.headers).json()
    codigo = next(x["codigo_barras"] for x in productos if x["id"] == p["id"])
    assert codigo == f"G{p['id']:09d}"


def test_verificar_no_escribe_el_codigo_interno(cliente_api, auth_admin):
    p = _producto(cliente_api, auth_admin.headers)

    r = cliente_api.post("/etiquetas/verificar", json={
        "modo": "productos",
        "producto_ids": [p["id"]],
        "cantidades": {},
    }, headers=auth_admin.headers)
    assert r.status_code == 200, r.text
    assert r.json()["productos"][0]["codigo_generado"] is True

    productos = cliente_api.get("/productos/", headers=auth_admin.headers).json()
    assert productos[0]["codigo_barras"] is None


def test_modo_categoria_incluye_solo_esa_categoria(cliente_api, auth_admin):
    _producto(cliente_api, auth_admin.headers, nombre="Café", categoria="Abarrotes")
    _producto(cliente_api, auth_admin.headers, nombre="Jabón", categoria="Limpieza")

    r = cliente_api.post("/etiquetas/verificar", json={
        "modo": "categoria",
        "categoria": "Limpieza",
        "cantidades": {},
    }, headers=auth_admin.headers)
    assert r.status_code == 200, r.text
    informe = r.json()
    assert informe["total_etiquetas"] == 1
    assert [p["nombre"] for p in informe["productos"]] == ["Jabón"]


def test_modo_todos_incluye_todo_el_inventario(cliente_api, auth_admin):
    _producto(cliente_api, auth_admin.headers, nombre="Café", categoria="Abarrotes")
    _producto(cliente_api, auth_admin.headers, nombre="Jabón", categoria="Limpieza")

    r = cliente_api.post("/etiquetas/verificar", json={
        "modo": "todos",
        "cantidades": {},
    }, headers=auth_admin.headers)
    assert r.status_code == 200, r.text
    assert r.json()["total_etiquetas"] == 2


def test_generar_guarda_la_hoja_en_el_historial(cliente_api, auth_admin):
    p = _producto(cliente_api, auth_admin.headers)
    _pdf(cliente_api, auth_admin.headers, {
        "modo": "productos",
        "producto_ids": [p["id"]],
        "cantidades": {str(p["id"]): 2},
    })

    historial = cliente_api.get("/etiquetas/", headers=auth_admin.headers).json()
    assert len(historial) == 1
    hoja = historial[0]
    assert hoja["total_etiquetas"] == 2
    assert hoja["hojas"] == 1
    assert hoja["total_productos"] == 1
    assert hoja["detalle"][0]["nombre"] == "Café"
    assert hoja["nombre_archivo"].endswith(".pdf")

    vista = cliente_api.get(f"/etiquetas/{hoja['id']}", headers=auth_admin.headers)
    assert vista.status_code == 200
    assert vista.headers["content-type"].startswith("application/pdf")
    assert "inline" in vista.headers["content-disposition"]

    descarga = cliente_api.get(
        f"/etiquetas/{hoja['id']}/descargar", headers=auth_admin.headers
    )
    assert descarga.status_code == 200
    assert "attachment" in descarga.headers["content-disposition"]


def test_historial_aislado_por_negocio(cliente_api, auth_admin, crear_usuario):
    p = _producto(cliente_api, auth_admin.headers)
    _pdf(cliente_api, auth_admin.headers, {
        "modo": "productos",
        "producto_ids": [p["id"]],
        "cantidades": {},
    })
    hoja_id = cliente_api.get("/etiquetas/", headers=auth_admin.headers).json()[0]["id"]

    otro = crear_usuario("otro_admin")
    headers = {"Authorization": f"Bearer {otro['token']}"}
    assert cliente_api.get("/etiquetas/", headers=headers).json() == []
    assert cliente_api.get(f"/etiquetas/{hoja_id}", headers=headers).status_code == 404


def test_cantidad_invalida_se_rechaza(cliente_api, auth_admin):
    p = _producto(cliente_api, auth_admin.headers)
    r = cliente_api.post("/etiquetas/verificar", json={
        "modo": "productos",
        "producto_ids": [p["id"]],
        "cantidades": {str(p["id"]): 0},
    }, headers=auth_admin.headers)
    assert r.status_code == 422
