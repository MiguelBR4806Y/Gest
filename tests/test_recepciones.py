"""Recepción de mercancía de proveedores: validación y carga."""
import io


def _subir(cliente, headers, texto, ruta="/recepciones/verificar", clave=None, **datos):
    cuerpo = {k: str(v) for k, v in datos.items()}
    cabeceras = dict(headers)
    if clave:
        cabeceras["Idempotency-Key"] = clave
    return cliente.post(
        ruta,
        files={"archivo": ("recepcion.csv", io.BytesIO(texto.encode("utf-8")), "text/csv")},
        data=cuerpo,
        headers=cabeceras,
    )


def _producto(cliente, headers, **datos):
    base = {"nombre": "Producto base", "categoria": "Abarrotes", "precio": "1", "stock": 0}
    r = cliente.post("/productos/", json={**base, **datos}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _proveedor(cliente, headers, nombre="Distribuidora X"):
    r = cliente.post("/proveedores/", json={"nombre": nombre}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


CSV_VALIDO = (
    "nombre;descripcion;categoria;codigo_barras;cantidad;costo;precio;stock_minimo\n"
    "Café;Molido oscuro;Abarrotes;7501001234567;10;70;95;5\n"
    "Pan;Integral;Abarrotes;;5;40;55;3\n"
)


def test_verificar_no_escribe_en_la_base(cliente_api, auth_admin):
    _producto(cliente_api, auth_admin.headers)
    _proveedor(cliente_api, auth_admin.headers)

    r = _subir(cliente_api, auth_admin.headers, CSV_VALIDO)
    assert r.status_code == 200, r.text
    informe = r.json()
    assert informe["resumen"]["validas"] == 2
    assert informe["resumen"]["fallidas"] == 0

    productos = cliente_api.get("/productos/", headers=auth_admin.headers).json()
    assert len(productos) == 1
    assert cliente_api.get("/compras/", headers=auth_admin.headers).json()["items"] == []


def test_confirmar_carga_stock_compra_y_proveedor(cliente_api, auth_admin):
    _producto(cliente_api, auth_admin.headers)
    proveedor = _proveedor(cliente_api, auth_admin.headers)

    r = _subir(
        cliente_api, auth_admin.headers, CSV_VALIDO,
        ruta="/recepciones/confirmar", proveedor_id=proveedor["id"],
    )
    assert r.status_code == 200, r.text
    resultado = r.json()
    assert resultado["cargados"] == 2
    assert resultado["compra"]["numero"].startswith("C-")
    assert resultado["compra"]["total"] == 900.0
    assert len(resultado["productos_aceptados"]) == 2

    productos = {p["nombre"]: p for p in cliente_api.get("/productos/", headers=auth_admin.headers).json()}
    cafe = productos["Café"]
    assert cafe["stock"] == 10
    assert cafe["costo"] == 70.0
    assert cafe["precio"] == 95.0
    assert cafe["proveedor_id"] == proveedor["id"]
    assert cafe["proveedor"] == "Distribuidora X"
    assert productos["Pan"]["codigo_barras"].startswith("G")

    compras = cliente_api.get("/compras/", headers=auth_admin.headers).json()
    assert compras["total"] == 1
    assert compras["items"][0]["proveedor_nombre"] == "Distribuidora X"


def test_filas_invalidas_no_se_cargan(cliente_api, auth_admin):
    _producto(cliente_api, auth_admin.headers)

    csv = (
        "nombre;categoria;codigo_barras;cantidad;costo;precio\n"
        "Bueno;Abarrotes;111;5;10;20\n"
        "CantidadCero;Abarrotes;222;0;10;20\n"
        "PrecioCero;Abarrotes;333;5;10;0\n"
        "MalaCategoria;Abarrotez;444;5;10;20\n"
        "Duplicado;Abarrotes;111;5;10;20\n"
        ";Abarrotes;555;5;10;20\n"
    )
    r = _subir(cliente_api, auth_admin.headers, csv)
    assert r.status_code == 200, r.text
    informe = r.json()
    assert informe["resumen"]["validas"] == 1
    assert informe["resumen"]["fallidas"] == 5

    motivos = [f["motivo"] for f in informe["fallidas"]]
    assert any("cantidad" in m.lower() for m in motivos)
    assert any("precio" in m.lower() for m in motivos)
    assert any("Categoría no reconocida" in m for m in motivos)
    assert any("duplicado" in m.lower() for m in motivos)
    assert any("Nombre" in m for m in motivos)

    # Ninguna fallida se cargó: solo existe el producto base.
    nombres = {p["nombre"] for p in cliente_api.get("/productos/", headers=auth_admin.headers).json()}
    assert nombres == {"Producto base"}


def test_confirmar_parcial_carga_solo_las_validas(cliente_api, auth_admin):
    _producto(cliente_api, auth_admin.headers)
    proveedor = _proveedor(cliente_api, auth_admin.headers)
    csv = (
        "nombre;categoria;codigo_barras;cantidad;costo;precio\n"
        "Bueno;Abarrotes;111;5;10;20\n"
        "CantidadCero;Abarrotes;222;0;10;20\n"
        "PrecioCero;Abarrotes;333;5;10;0\n"
    )
    r = _subir(
        cliente_api, auth_admin.headers, csv,
        ruta="/recepciones/confirmar", proveedor_id=proveedor["id"], clave="recepcion-parcial-1",
    )
    assert r.status_code == 200, r.text
    assert r.json()["cargados"] == 1

    nombres = {p["nombre"] for p in cliente_api.get("/productos/", headers=auth_admin.headers).json()}
    assert "Bueno" in nombres
    assert "CantidadCero" not in nombres
    assert "PrecioCero" not in nombres


def test_categoria_nueva_se_acepta_si_se_permite(cliente_api, auth_admin):
    _producto(cliente_api, auth_admin.headers)
    csv = (
        "nombre;categoria;codigo_barras;cantidad;costo;precio\n"
        "MalaCategoria;Abarrotez;444;5;10;20\n"
    )
    estricto = _subir(cliente_api, auth_admin.headers, csv).json()
    assert estricto["resumen"]["fallidas"] == 1

    permisivo = _subir(
        cliente_api, auth_admin.headers, csv,
        permitir_nuevas_categorias="true",
    ).json()
    assert permisivo["resumen"]["validas"] == 1
    assert permisivo["validas"][0]["categoria"] == "Abarrotez"


def test_sumar_stock_y_recalcular_costo_promedio(cliente_api, auth_admin):
    existente = _producto(
        cliente_api, auth_admin.headers,
        nombre="Existente", codigo_barras="777", stock=3, costo="10", precio="20",
    )
    proveedor = _proveedor(cliente_api, auth_admin.headers)
    csv = (
        "nombre;categoria;codigo_barras;cantidad;costo;precio\n"
        "Existente;Abarrotes;777;7;30;25\n"
    )
    r = _subir(
        cliente_api, auth_admin.headers, csv,
        ruta="/recepciones/confirmar", proveedor_id=proveedor["id"], clave="recepcion-stock-1",
    )
    assert r.status_code == 200, r.text

    productos = cliente_api.get("/productos/", headers=auth_admin.headers).json()
    actual = next(p for p in productos if p["id"] == existente["id"])
    assert actual["stock"] == 10
    assert actual["costo"] == 24.0
    assert actual["precio"] == 25.0


def test_idempotencia_no_duplica_la_compra(cliente_api, auth_admin):
    _producto(cliente_api, auth_admin.headers)
    proveedor = _proveedor(cliente_api, auth_admin.headers)
    csv = (
        "nombre;categoria;codigo_barras;cantidad;costo;precio\n"
        "Café;Abarrotes;888;5;10;20\n"
    )
    primera = _subir(
        cliente_api, auth_admin.headers, csv,
        ruta="/recepciones/confirmar", proveedor_id=proveedor["id"], clave="recepcion-idem-1",
    )
    assert primera.status_code == 200, primera.text

    segunda = _subir(
        cliente_api, auth_admin.headers, csv,
        ruta="/recepciones/confirmar", proveedor_id=proveedor["id"], clave="recepcion-idem-1",
    )
    assert segunda.status_code == 200, segunda.text
    assert segunda.json()["repetida"] is True

    productos = cliente_api.get("/productos/", headers=auth_admin.headers).json()
    cafe = next(p for p in productos if p["nombre"] == "Café")
    assert cafe["stock"] == 5
    compras = cliente_api.get("/compras/", headers=auth_admin.headers).json()
    assert compras["total"] == 1


def test_crea_el_proveedor_si_no_existe(cliente_api, auth_admin):
    _producto(cliente_api, auth_admin.headers)
    r = _subir(
        cliente_api, auth_admin.headers, CSV_VALIDO,
        ruta="/recepciones/confirmar",
        proveedor_nombre="Proveedor Nuevo",
        proveedor_telefono="8888-1234",
        clave="recepcion-proveedor-1",
    )
    assert r.status_code == 200, r.text
    assert r.json()["proveedor"]["nombre"] == "Proveedor Nuevo"

    proveedores = cliente_api.get("/proveedores/", headers=auth_admin.headers).json()
    assert any(p["nombre"] == "Proveedor Nuevo" for p in proveedores)
