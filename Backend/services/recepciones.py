"""Verificación y carga de mercancía recibida de un proveedor.

La verificación es de solo lectura: devuelve las filas válidas y un reporte de
las fallidas con el motivo. La confirmación vuelve a validar, carga únicamente
las filas válidas y crea la compra, el gasto y los movimientos de inventario.
"""
from __future__ import annotations

import csv
import difflib
import io
from datetime import datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError

from Backend.db.models import (
    Compra,
    CompraItem,
    Gasto,
    Movimiento,
    Producto,
    Proveedor,
    Usuario,
)
from Backend.dinero import dinero, multiplicar, sumar
from Backend.models.schema import MAX_CANTIDAD, MAX_PRECIO, ProveedorCrear
from Backend.routers.productos import (
    MAX_FILAS_IMPORT,
    _decodificar_csv,
    _detectar_delimitador,
    _normalizar_cabecera,
    _texto_celda,
)
from Backend.security import sanear_texto
from Backend.services.etiquetas import codigo_interno

COLUMNAS_RECEPCION = [
    ("nombre", {"nombre", "producto", "articulo"}),
    ("descripcion", {"descripcion", "detalle"}),
    ("categoria", {"categoria", "rubro", "linea"}),
    ("codigo_barras", {"codigobarras", "codigo", "codigodebarras", "sku", "barra"}),
    ("cantidad", {"cantidad", "recibido", "existencia", "stock"}),
    ("costo", {"costo", "costocompra", "costounitario"}),
    ("precio", {"precio", "precioventa", "preciocordobas", "precioc"}),
    ("stock_minimo", {"stockminimo", "minimo", "stockmin"}),
    ("proveedor", {"proveedor", "suplidor"}),
]

PLANTILLA_RECEPCION = """nombre;descripcion;categoria;codigo_barras;cantidad;costo;precio;stock_minimo;proveedor
Café molido 500g;Molido oscuro;Abarrotes;7501001234567;24;70.00;95.00;5;Distribuidora X
Pan de molde integral;Integral con semillas;Panadería;;12;40.00;55.00;3;Distribuidora X
"""


# ── Lectura y normalización del CSV ──

def _mapear_columnas(cabeceras: list[str]) -> dict[str, str]:
    normalizadas = {_normalizar_cabecera(c): c for c in cabeceras if c}
    mapa: dict[str, str] = {}
    for campo, alias in COLUMNAS_RECEPCION:
        for nombre in alias:
            if nombre in normalizadas:
                mapa[campo] = normalizadas[nombre]
                break
    if "nombre" not in mapa:
        raise ValueError("El CSV debe tener una columna 'nombre' (o 'producto')")
    if "cantidad" not in mapa:
        raise ValueError("El CSV debe tener una columna 'cantidad' (o 'recibido')")
    return mapa


def leer_csv(contenido: bytes) -> tuple[list[dict], dict[str, str]]:
    texto = _decodificar_csv(contenido)
    delimitador = _detectar_delimitador(texto)
    lector = csv.DictReader(io.StringIO(texto), delimiter=delimitador)
    try:
        mapa = _mapear_columnas(lector.fieldnames or [])
    except ValueError as error:
        raise ValueError(str(error)) from error
    return list(lector), mapa


def _normalizar_categoria(texto: str) -> str:
    return _normalizar_cabecera(texto)


def _parsear_decimal(valor: str | None) -> Decimal | None:
    if valor is None:
        return None
    texto = str(valor).strip().upper().replace("C$", "").replace("US$", "")
    texto = texto.replace("$", "").replace(" ", "")
    if not texto:
        return None

    if "," in texto and "." in texto:
        if texto.rfind(",") > texto.rfind("."):
            texto = texto.replace(".", "").replace(",", ".")
        else:
            texto = texto.replace(",", "")
    elif "," in texto:
        partes = texto.split(",")
        if len(partes) == 2 and 1 <= len(partes[1]) <= 2:
            texto = texto.replace(",", ".")
        else:
            texto = texto.replace(",", "")

    try:
        numero = Decimal(texto)
    except (InvalidOperation, ValueError):
        return None
    if not numero.is_finite():
        return None
    return dinero(numero)


def _parsear_entero(valor: str | None) -> int | None:
    if valor is None:
        return None
    texto = str(valor).strip().replace(" ", "")
    if not texto:
        return None
    try:
        numero = Decimal(texto)
    except (InvalidOperation, ValueError):
        return None
    if not numero.is_finite() or numero != numero.to_integral_value():
        return None
    return int(numero)


def _categorias(session, usuario_id: int) -> dict[str, str]:
    filas = session.query(Producto.categoria).filter(
        Producto.usuario_id == usuario_id,
        Producto.categoria.isnot(None),
        Producto.categoria != "",
    ).distinct().all()
    return {_normalizar_categoria(nombre): nombre for (nombre,) in filas}


# ── Validación ──

def _falla(fila: int, nombre: str, campo: str, valor, motivo: str, sugerencia: str = "") -> dict:
    return {
        "fila": fila,
        "nombre": nombre,
        "campo": campo,
        "valor": "" if valor is None else str(valor)[:80],
        "motivo": motivo,
        "sugerencia": sugerencia,
    }


def validar_recepcion(
    session,
    usuario_id: int,
    filas: list[dict],
    mapa: dict[str, str],
    permitir_nuevas_categorias: bool = False,
    actualizar_precios: bool = True,
) -> dict:
    existentes = session.query(Producto).filter(
        Producto.usuario_id == usuario_id
    ).all()
    por_codigo = {p.codigo_barras: p for p in existentes if p.codigo_barras}
    por_nombre = {_normalizar_categoria(p.nombre): p for p in existentes}
    categorias = _categorias(session, usuario_id)
    sin_categorias = not categorias
    tasa = session.query(Usuario.tasa_cambio).filter(
        Usuario.id == usuario_id
    ).scalar() or 36.0

    validas: list[dict] = []
    fallidas: list[dict] = []
    advertencias: list[dict] = []
    codigos_vistos: dict[str, int] = {}
    nombres_vistos: dict[str, int] = {}

    for indice, fila in enumerate(filas, start=2):
        if indice - 1 > MAX_FILAS_IMPORT:
            fallidas.append(_falla(
                indice, "", "archivo", "",
                f"Se superó el máximo de {MAX_FILAS_IMPORT} filas",
            ))
            break

        nombre_crudo = _texto_celda(fila, mapa, "nombre") or ""
        nombre = sanear_texto(nombre_crudo, 120)
        if len(nombre) < 2 or sum(c.isalpha() for c in nombre) < 2:
            fallidas.append(_falla(
                indice, nombre, "nombre", nombre_crudo,
                "Nombre vacío o inválido: debe tener al menos 2 letras",
            ))
            continue

        descripcion = sanear_texto(_texto_celda(fila, mapa, "descripcion") or "", 300) or None

        cantidad = _parsear_entero(_texto_celda(fila, mapa, "cantidad"))
        if cantidad is None or cantidad <= 0:
            fallidas.append(_falla(
                indice, nombre, "cantidad", _texto_celda(fila, mapa, "cantidad"),
                "La cantidad debe ser un entero mayor que cero",
            ))
            continue
        if cantidad > MAX_CANTIDAD:
            fallidas.append(_falla(
                indice, nombre, "cantidad", cantidad,
                f"La cantidad supera el máximo de {MAX_CANTIDAD}",
            ))
            continue

        precio = _parsear_decimal(_texto_celda(fila, mapa, "precio"))
        if precio is None or precio <= 0:
            fallidas.append(_falla(
                indice, nombre, "precio", _texto_celda(fila, mapa, "precio"),
                "El precio es obligatorio y debe ser mayor que cero",
            ))
            continue
        if precio > MAX_PRECIO:
            fallidas.append(_falla(
                indice, nombre, "precio", precio,
                f"El precio supera el máximo de C$ {MAX_PRECIO:,.2f}",
            ))
            continue

        codigo = (_texto_celda(fila, mapa, "codigo_barras") or "").replace(" ", "")
        if codigo and not all(c.isalnum() or c in "-_." for c in codigo):
            fallidas.append(_falla(
                indice, nombre, "codigo_barras", codigo,
                "El código solo admite letras, números y - _ .",
            ))
            continue
        if len(codigo) > 64:
            fallidas.append(_falla(
                indice, nombre, "codigo_barras", codigo, "El código supera 64 caracteres",
            ))
            continue

        existente = por_codigo.get(codigo) if codigo else None
        if existente is None:
            existente = por_nombre.get(_normalizar_categoria(nombre))

        if codigo:
            fila_previa = codigos_vistos.get(codigo)
            if fila_previa:
                fallidas.append(_falla(
                    indice, nombre, "codigo_barras", codigo,
                    f"Código duplicado dentro del archivo (ya aparece en la fila {fila_previa})",
                ))
                continue
            codigos_vistos[codigo] = indice

        clave_nombre = _normalizar_categoria(nombre)
        fila_previa = nombres_vistos.get(clave_nombre)
        if fila_previa:
            fallidas.append(_falla(
                indice, nombre, "nombre", nombre,
                f"Producto repetido dentro del archivo (fila {fila_previa})",
            ))
            continue
        nombres_vistos[clave_nombre] = indice

        costo_crudo = _texto_celda(fila, mapa, "costo")
        costo = _parsear_decimal(costo_crudo)
        if costo_crudo is not None and costo is None:
            fallidas.append(_falla(
                indice, nombre, "costo", costo_crudo, "El costo no es un número válido",
            ))
            continue
        if costo is None or costo <= 0:
            if existente is not None and dinero(existente.costo) > 0:
                costo = dinero(existente.costo)
                advertencias.append({
                    "fila": indice,
                    "nombre": nombre,
                    "motivo": f"Sin costo; se usa el costo actual C$ {costo:,.2f}",
                })
            else:
                fallidas.append(_falla(
                    indice, nombre, "costo", _texto_celda(fila, mapa, "costo"),
                    "El costo es obligatorio y debe ser mayor que cero",
                ))
                continue
        if costo > MAX_PRECIO:
            fallidas.append(_falla(
                indice, nombre, "costo", costo,
                f"El costo supera el máximo de C$ {MAX_PRECIO:,.2f}",
            ))
            continue

        categoria_cruda = _texto_celda(fila, mapa, "categoria")
        if categoria_cruda:
            clave = _normalizar_categoria(categoria_cruda)
            categoria = categorias.get(clave)
            if categoria is None and sin_categorias:
                # Catálogo sin categorías: no hay referencia contra la cual validar.
                categoria = sanear_texto(categoria_cruda, 80)
                categorias[clave] = categoria
            if categoria is None:
                if not permitir_nuevas_categorias:
                    sugerencias = difflib.get_close_matches(
                        categoria_cruda, list(categorias.values()), n=1, cutoff=0.6
                    )
                    sugerencia = f"¿Quisiste decir «{sugerencias[0]}»?" if sugerencias else ""
                    fallidas.append(_falla(
                        indice, nombre, "categoria", categoria_cruda,
                        "Categoría no reconocida en el catálogo", sugerencia,
                    ))
                    continue
                categoria = sanear_texto(categoria_cruda, 80)
                categorias[clave] = categoria
        else:
            categoria = existente.categoria if existente is not None else None
            if not categoria:
                if not permitir_nuevas_categorias:
                    fallidas.append(_falla(
                        indice, nombre, "categoria", "",
                        "Falta la categoría y el producto es nuevo",
                    ))
                    continue
                categoria = "General"
                categorias[_normalizar_categoria(categoria)] = categoria
                advertencias.append({
                    "fila": indice,
                    "nombre": nombre,
                    "motivo": "Sin categoría; se asignó «General»",
                })

        minimo_crudo = _texto_celda(fila, mapa, "stock_minimo")
        minimo = _parsear_entero(minimo_crudo)
        if minimo_crudo is not None and minimo is None:
            fallidas.append(_falla(
                indice, nombre, "stock_minimo", minimo_crudo,
                "El stock mínimo debe ser un entero",
            ))
            continue
        if minimo is None:
            minimo = int(existente.stock_minimo) if existente is not None else 5
        elif minimo < 0:
            fallidas.append(_falla(
                indice, nombre, "stock_minimo", minimo, "El stock mínimo no puede ser negativo",
            ))
            continue

        if precio < costo:
            advertencias.append({
                "fila": indice,
                "nombre": nombre,
                "motivo": "El precio de venta es menor que el costo",
            })

        codigo_final = codigo or None
        if existente is not None:
            if not codigo_final and existente.codigo_barras:
                codigo_final = existente.codigo_barras
            elif codigo_final and existente.codigo_barras and codigo_final != existente.codigo_barras:
                advertencias.append({
                    "fila": indice,
                    "nombre": nombre,
                    "motivo": f"El producto ya tiene el código {existente.codigo_barras}; se conserva",
                })
                codigo_final = existente.codigo_barras
            if _normalizar_categoria(nombre) != _normalizar_categoria(existente.nombre):
                advertencias.append({
                    "fila": indice,
                    "nombre": nombre,
                    "motivo": f"Se actualizará el nombre actual «{existente.nombre}»",
                })

        precio_final = precio
        if existente is not None and not actualizar_precios:
            precio_final = dinero(existente.precio)
            if dinero(precio) != precio_final:
                advertencias.append({
                    "fila": indice,
                    "nombre": nombre,
                    "motivo": "No se actualizará el precio (opción desactivada)",
                })

        validas.append({
            "fila": indice,
            "producto_id": existente.id if existente is not None else None,
            "accion": "actualizar" if existente is not None else "crear",
            "nombre": nombre,
            "descripcion": descripcion,
            "categoria": categoria,
            "codigo_barras": codigo_final,
            "cantidad": cantidad,
            "costo": costo,
            "precio": precio_final,
            "precio_dolar": dinero(precio_final / dinero(tasa)) if tasa else dinero(0),
            "stock_minimo": minimo,
        })

    total = sumar(
        multiplicar(item["costo"], item["cantidad"]) for item in validas
    )
    resumen = {
        "total_filas": len(filas),
        "validas": len(validas),
        "fallidas": len(fallidas),
        "nuevos": sum(1 for item in validas if item["accion"] == "crear"),
        "actualizados": sum(1 for item in validas if item["accion"] == "actualizar"),
        "total_compra": float(total),
        "total_compra_texto": f"C$ {total:,.2f}",
    }
    return {
        "ok": True,
        "resumen": resumen,
        "validas": [_publica(item) for item in validas],
        "fallidas": fallidas,
        "advertencias": advertencias,
        "_validas": validas,
    }


def _publica(item: dict) -> dict:
    return {
        **item,
        "costo": float(item["costo"]),
        "precio": float(item["precio"]),
        "precio_dolar": float(item["precio_dolar"]),
    }


def solo_reporte(informe: dict) -> dict:
    return {k: v for k, v in informe.items() if not k.startswith("_")}


# ── Confirmación ──

def _resolver_proveedor(
    session,
    usuario_id: int,
    proveedor_id: int | None,
    datos_proveedor: dict | None,
) -> Proveedor:
    if proveedor_id:
        proveedor = session.query(Proveedor).filter(
            Proveedor.id == proveedor_id,
            Proveedor.usuario_id == usuario_id,
        ).first()
        if not proveedor:
            raise ValueError("Proveedor no encontrado")
        return proveedor

    if not datos_proveedor or not datos_proveedor.get("nombre"):
        raise ValueError("Selecciona un proveedor o escribe su nombre")

    limpio = ProveedorCrear(**datos_proveedor)
    existente = session.query(Proveedor).filter(
        Proveedor.usuario_id == usuario_id,
        Proveedor.nombre.ilike(limpio.nombre),
    ).first()
    if existente:
        return existente

    proveedor = Proveedor(usuario_id=usuario_id, **limpio.model_dump())
    session.add(proveedor)
    session.flush()
    return proveedor


def _compra_existente(session, usuario_id: int, clave: str | None) -> Compra | None:
    if not clave:
        return None
    return session.query(Compra).filter(
        Compra.usuario_id == usuario_id,
        Compra.idempotency_key == clave,
    ).first()


def _serializar_compra(compra: Compra) -> dict:
    return {
        "id": compra.id,
        "numero": compra.numero,
        "total": float(dinero(compra.total)),
        "proveedor_id": compra.proveedor_id,
        "nota": compra.nota,
        "estado": compra.estado,
        "fecha": compra.fecha.isoformat() if compra.fecha else None,
    }


def _respuesta(
    compra: Compra,
    informe: dict,
    proveedor: Proveedor,
    repetida: bool = False,
) -> dict:
    productos = [item["producto_id"] for item in informe["_validas"] if item["producto_id"]]
    return {
        "ok": True,
        "repetida": repetida,
        "compra": _serializar_compra(compra),
        "proveedor": {
            "id": proveedor.id,
            "nombre": proveedor.nombre,
            "contacto": proveedor.contacto,
            "email": proveedor.email,
            "telefono": proveedor.telefono,
        },
        "cargados": len(informe["_validas"]),
        "productos_aceptados": productos,
        "resumen": informe["resumen"],
        "fallidas": informe["fallidas"],
        "advertencias": informe["advertencias"],
    }


def confirmar_recepcion(
    session,
    usuario_id: int,
    filas: list[dict],
    mapa: dict[str, str],
    proveedor_id: int | None,
    datos_proveedor: dict | None,
    permitir_nuevas_categorias: bool,
    actualizar_precios: bool,
    nota: str | None,
    idempotency_key: str | None,
) -> dict:
    existente = _compra_existente(session, usuario_id, idempotency_key)
    if existente is not None:
        proveedor = session.query(Proveedor).filter(
            Proveedor.id == existente.proveedor_id
        ).first()
        if proveedor is None:
            proveedor = Proveedor(id=0, nombre="Proveedor", usuario_id=usuario_id)
        informe = {
            "resumen": {
                "total_filas": 0, "validas": 0, "fallidas": 0,
                "nuevos": 0, "actualizados": 0,
                "total_compra": float(dinero(existente.total)),
                "total_compra_texto": f"C$ {dinero(existente.total):,.2f}",
            },
            "_validas": [],
            "fallidas": [],
            "advertencias": [],
        }
        return _respuesta(existente, informe, proveedor, repetida=True)

    informe = validar_recepcion(
        session, usuario_id, filas, mapa,
        permitir_nuevas_categorias=permitir_nuevas_categorias,
        actualizar_precios=actualizar_precios,
    )
    validas = informe["_validas"]
    if not validas:
        raise ValueError("No hay filas válidas para cargar")

    proveedor = _resolver_proveedor(session, usuario_id, proveedor_id, datos_proveedor)
    total = sumar(multiplicar(item["costo"], item["cantidad"]) for item in validas)

    nota_final = sanear_texto(nota or "", 300) or None
    compra = Compra(
        usuario_id=usuario_id,
        proveedor_id=proveedor.id,
        total=total,
        estado="completada",
        nota=nota_final,
        idempotency_key=idempotency_key,
        fecha=datetime.now().astimezone(),
    )
    session.add(compra)
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        otro = _compra_existente(session, usuario_id, idempotency_key)
        if otro is not None:
            proveedor = session.query(Proveedor).filter(
                Proveedor.id == otro.proveedor_id
            ).first() or Proveedor(id=0, nombre="Proveedor", usuario_id=usuario_id)
            informe["_validas"] = []
            return _respuesta(otro, informe, proveedor, repetida=True)
        raise
    compra.numero = f"C-{compra.id:06d}"

    ids = [item["producto_id"] for item in validas if item["producto_id"]]
    bloqueados = {
        p.id: p
        for p in session.query(Producto).filter(
            Producto.usuario_id == usuario_id,
            Producto.id.in_(ids),
        ).order_by(Producto.id).with_for_update(of=Producto).all()
    } if ids else {}

    for item in validas:
        producto = bloqueados.get(item["producto_id"]) if item["producto_id"] else None

        if producto is None:
            producto = Producto(
                usuario_id=usuario_id,
                nombre=item["nombre"],
                descripcion=item["descripcion"],
                categoria=item["categoria"],
                codigo_barras=item["codigo_barras"],
                stock=0,
                stock_minimo=item["stock_minimo"],
                precio=item["precio"],
                precio_dolar=item["precio_dolar"],
                costo=item["costo"],
                proveedor_id=proveedor.id,
            )
            session.add(producto)
            session.flush()
            if not producto.codigo_barras:
                base = codigo_interno(producto)
                candidato = base
                sufijo = 0
                while session.query(Producto.id).filter(
                    Producto.usuario_id == usuario_id,
                    Producto.codigo_barras == candidato,
                    Producto.id != producto.id,
                ).first():
                    sufijo += 1
                    candidato = f"{base}{sufijo}"
                producto.codigo_barras = candidato
                session.flush()
        else:
            if item["nombre"]:
                producto.nombre = item["nombre"]
            if item["descripcion"]:
                producto.descripcion = item["descripcion"]
            producto.categoria = item["categoria"]
            producto.stock_minimo = item["stock_minimo"]
            producto.proveedor_id = proveedor.id
            if item["codigo_barras"] and not producto.codigo_barras:
                producto.codigo_barras = item["codigo_barras"]
            if actualizar_precios:
                producto.precio = item["precio"]
                producto.precio_dolar = item["precio_dolar"]

        stock_previo = int(producto.stock or 0)
        costo_previo = dinero(producto.costo)
        nuevo_stock = stock_previo + int(item["cantidad"])
        costo_nuevo = dinero(
            (multiplicar(costo_previo, stock_previo) + multiplicar(item["costo"], item["cantidad"]))
            / nuevo_stock
        )

        resultado = session.execute(
            update(Producto)
            .where(Producto.id == producto.id, Producto.usuario_id == usuario_id)
            .values(stock=Producto.stock + int(item["cantidad"]), costo=costo_nuevo)
        )
        if resultado.rowcount != 1:
            raise ValueError("No se pudo actualizar el stock")

        session.add(CompraItem(
            compra_id=compra.id,
            producto_id=producto.id,
            cantidad=int(item["cantidad"]),
            costo_unitario=item["costo"],
        ))
        session.add(Movimiento(
            producto_id=producto.id,
            tipo="entrada",
            cantidad=int(item["cantidad"]),
        ))
        item["producto_id"] = producto.id

    session.add(Gasto(
        usuario_id=usuario_id,
        proveedor_id=proveedor.id,
        compra_id=compra.id,
        concepto=f"Compra {compra.numero}",
        categoria="compra",
        monto=total,
        fecha=compra.fecha,
    ))
    session.flush()

    from Backend.auditoria import registrar_evento

    registrar_evento(
        session, usuario_id, "recepcion_confirmada", "compra", compra.id,
        f"{compra.numero} proveedor={proveedor.nombre} total={total}",
    )

    informe["resumen"]["total_compra"] = float(total)
    informe["resumen"]["total_compra_texto"] = f"C$ {total:,.2f}"
    return _respuesta(compra, informe, proveedor)
