"""Generación de hojas de etiquetas con código de barras.

Cada hoja carta lleva 24 etiquetas (4 columnas × 6 filas). La etiqueta muestra
el nombre, la descripción, el precio y un código Code128. Los productos sin
código reciben uno interno y estable basado en su id.
"""
from __future__ import annotations

import io
import json
import os
import re
import secrets
import string
import uuid

from reportlab.graphics.barcode import code128
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
from sqlalchemy import update

from Backend.db.models import EtiquetaPdf, Producto
from Backend.dinero import a_texto, dinero
from Backend.security import dentro_de, sanear_texto
from Backend.tiempo import ahora_local

ETIQUETAS_DIR = "etiquetas"

ETIQUETAS_POR_HOJA = 24
COLUMNAS = 4
FILAS = 6
MAX_ETIQUETAS = 2000
MAX_POR_PRODUCTO = 50
PREFIJO_INTERNO = "G"

_MARGEN = 14.4  # 0.2 in
_GRIS = HexColor("#9aa0a6")
_GRIS_CLARO = HexColor("#d7dbdf")
_NEGRO = HexColor("#1c1a19")


def codigo_interno(producto: Producto) -> str:
    return f"{PREFIJO_INTERNO}{int(producto.id):09d}"


def _codigo_disponible(session, usuario_id: int, producto: Producto, usados: set[str]) -> str:
    base = codigo_interno(producto)
    candidato = base
    for intento in range(100):
        if candidato not in usados and not session.query(Producto.id).filter(
            Producto.usuario_id == usuario_id,
            Producto.codigo_barras == candidato,
            Producto.id != producto.id,
        ).first():
            return candidato
        sufijo = "".join(secrets.choice(string.digits) for _ in range(4))
        candidato = f"{base}{sufijo}" if intento else base
    return f"{base}{secrets.token_hex(3)}"[:64]


def asegurar_codigos(session, usuario_id: int, productos: list[Producto]) -> None:
    """Asigna código interno a los productos que no tengan uno."""
    usados = {p.codigo_barras for p in productos if p.codigo_barras}
    cambios: list[Producto] = []
    for producto in productos:
        if producto.codigo_barras:
            continue
        codigo = _codigo_disponible(session, usuario_id, producto, usados)
        usados.add(codigo)
        producto.codigo_barras = codigo
        cambios.append(producto)

    for producto in cambios:
        session.execute(
            update(Producto)
            .where(Producto.id == producto.id, Producto.usuario_id == usuario_id)
            .values(codigo_barras=producto.codigo_barras)
        )
    if cambios:
        session.flush()


def _cantidad(cantidades: dict[int, int], producto: Producto) -> int:
    valor = cantidades.get(producto.id)
    if valor is None:
        valor = cantidades.get(str(producto.id), 1)  # type: ignore[arg-type]
    try:
        return max(1, min(MAX_POR_PRODUCTO, int(valor)))
    except (TypeError, ValueError):
        return 1


def construir_plan(productos: list[Producto], cantidades: dict[int, int]) -> tuple[list[dict], list[dict]]:
    """Agrupa productos con su cantidad de etiquetas y recoge advertencias."""
    plan: list[dict] = []
    avisos: list[dict] = []
    total = 0

    for producto in productos:
        etiquetas = _cantidad(cantidades, producto)
        total += etiquetas
        if total > MAX_ETIQUETAS:
            raise ValueError(f"No se pueden generar más de {MAX_ETIQUETAS} etiquetas por PDF")

        precio = dinero(producto.precio)
        codigo = producto.codigo_barras or codigo_interno(producto)
        if not producto.codigo_barras:
            avisos.append({
                "producto_id": producto.id,
                "nombre": producto.nombre,
                "motivo": f"Sin código de barras; se generará {codigo}",
            })
        if precio <= 0:
            avisos.append({
                "producto_id": producto.id,
                "nombre": producto.nombre,
                "motivo": "El precio es C$ 0.00",
            })
        if int(producto.stock or 0) <= 0:
            avisos.append({
                "producto_id": producto.id,
                "nombre": producto.nombre,
                "motivo": "Sin existencias en inventario",
            })

        plan.append({
            "producto_id": producto.id,
            "nombre": sanear_texto(producto.nombre, 120),
            "descripcion": sanear_texto(producto.descripcion or "", 300),
            "codigo_barras": codigo,
            "codigo_generado": not bool(producto.codigo_barras),
            "precio": float(precio),
            "precio_texto": f"C$ {a_texto(precio)}",
            "etiquetas": etiquetas,
            "stock": int(producto.stock or 0),
        })

    return plan, avisos


def _recortar(c: canvas.Canvas, texto: str, fuente: str, tamano: float, ancho: float) -> str:
    texto = sanear_texto(texto, 300)
    if c.stringWidth(texto, fuente, tamano) <= ancho:
        return texto
    puntos = "…"
    while texto and c.stringWidth(texto + puntos, fuente, tamano) > ancho:
        texto = texto[:-1]
    return texto + puntos


def _envolver(
    c: canvas.Canvas,
    texto: str,
    fuente: str,
    tamano: float,
    ancho: float,
    max_lineas: int,
) -> list[str]:
    palabras = sanear_texto(texto, 120).split()
    if not palabras:
        return []
    lineas: list[str] = []
    actual = ""
    for palabra in palabras:
        prueba = f"{actual} {palabra}".strip()
        if c.stringWidth(prueba, fuente, tamano) <= ancho:
            actual = prueba
            continue
        if actual:
            lineas.append(actual)
            actual = palabra
        else:
            lineas.append(_recortar(c, palabra, fuente, tamano, ancho))
            actual = ""
        if len(lineas) == max_lineas:
            break
    if actual and len(lineas) < max_lineas:
        lineas.append(actual)

    if len(lineas) == max_lineas:
        lineas[-1] = _recortar(c, lineas[-1], fuente, tamano, ancho)
    return lineas


def _bar_code(valor: str, ancho: float, alto: float) -> code128.Code128:
    # Code128 solo admite ASCII imprimible; se descarta cualquier otro carácter.
    valor = "".join(c for c in str(valor) if 32 <= ord(c) < 127) or "0"
    codigo = code128.Code128(valor, barHeight=alto, barWidth=0.6, humanReadable=False)
    if codigo.width > ancho:
        codigo = code128.Code128(
            valor,
            barHeight=alto,
            barWidth=max(0.15, 0.6 * ancho / codigo.width),
            humanReadable=False,
        )
    return codigo


def _dibujar_etiqueta(
    c: canvas.Canvas,
    item: dict,
    x: float,
    y: float,
    ancho: float,
    alto: float,
    nombre_negocio: str,
) -> None:
    padding = 5.0
    interior = ancho - padding * 2
    borde = 1.0

    c.saveState()
    c.setStrokeColor(_GRIS_CLARO)
    c.setLineWidth(borde)
    c.setDash(1.5, 2)
    c.rect(x, y, ancho, alto, stroke=1, fill=0)
    c.setDash()
    c.restoreState()

    # Nombre: hasta dos líneas en negrita.
    c.setFillColor(_NEGRO)
    c.setFont("Helvetica-Bold", 9.5)
    lineas = _envolver(c, item["nombre"], "Helvetica-Bold", 9.5, interior, 2)
    base = y + alto - 14
    for linea in lineas:
        c.drawString(x + padding, base, linea)
        base -= 11

    # Descripción: una sola línea pequeña.
    if item["descripcion"]:
        c.setFont("Helvetica", 7)
        c.setFillColor(_GRIS)
        c.drawString(
            x + padding,
            y + alto - 42,
            _recortar(c, item["descripcion"], "Helvetica", 7, interior),
        )

    # Precio destacado.
    c.setFillColor(_NEGRO)
    c.setFont("Helvetica-Bold", 14)
    c.drawString(
        x + padding,
        y + alto - 61,
        _recortar(c, item["precio_texto"], "Helvetica-Bold", 14, interior),
    )

    # Código de barras.
    alto_barras = 30.0
    barcode = _bar_code(item["codigo_barras"], interior, alto_barras)
    barcode.drawOn(c, x + padding, y + 19)

    # Código legible y nombre del negocio en el pie.
    c.setFont("Helvetica", 6)
    c.setFillColor(_GRIS)
    c.drawString(x + padding, y + 8, item["codigo_barras"][:40])
    if nombre_negocio:
        c.setFont("Helvetica", 5)
        negocio = _recortar(c, nombre_negocio, "Helvetica", 5, interior / 2)
        c.drawRightString(x + ancho - padding, y + 8, negocio)


def _nombre_carpeta(nombre: str) -> str:
    limpio = re.sub(r"[^\w\s-]", "", nombre or "").strip()
    limpio = re.sub(r"\s+", "_", limpio)
    return limpio or "Negocio"


def guardar_hoja(
    session,
    usuario_id: int,
    pdf: bytes,
    plan: list[dict],
    nombre_negocio: str,
    zona_horaria: str,
) -> EtiquetaPdf:
    """Guarda el PDF en disco y registra sus metadatos para el historial."""
    fecha_local = ahora_local(zona_horaria)
    carpeta = os.path.join(
        ETIQUETAS_DIR,
        _nombre_carpeta(nombre_negocio),
        fecha_local.strftime("%Y-%m-%d"),
    )
    os.makedirs(carpeta, exist_ok=True)

    nombre_archivo = (
        f"etiquetas_{fecha_local.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}.pdf"
    )
    ruta = os.path.join(carpeta, nombre_archivo)
    with open(ruta, "wb") as archivo:
        archivo.write(pdf)

    detalle = [
        {
            "nombre": item["nombre"],
            "codigo": item["codigo_barras"],
            "etiquetas": item["etiquetas"],
        }
        for item in plan[:200]
    ]
    hoja = EtiquetaPdf(
        usuario_id=usuario_id,
        nombre_archivo=nombre_archivo,
        ruta=ruta,
        total_etiquetas=sum(item["etiquetas"] for item in plan),
        hojas=(sum(item["etiquetas"] for item in plan) + ETIQUETAS_POR_HOJA - 1)
        // ETIQUETAS_POR_HOJA,
        total_productos=len(plan),
        detalle=json.dumps(detalle, ensure_ascii=False),
    )
    session.add(hoja)
    session.flush()
    return hoja


def ruta_segura(hoja: EtiquetaPdf) -> str | None:
    """Ruta absoluta solo si sigue dentro de la carpeta de etiquetas."""
    ruta = os.path.abspath(hoja.ruta)
    if not dentro_de(os.path.abspath(ETIQUETAS_DIR), ruta):
        return None
    if not os.path.isfile(ruta):
        return None
    return ruta


def generar_pdf_etiquetas(plan: list[dict], nombre_negocio: str = "") -> bytes:
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=letter)
    c.setTitle("Etiquetas de productos")
    c.setAuthor(sanear_texto(nombre_negocio, 120) or "Bravo's Gest")

    ancho_pagina, alto_pagina = letter
    ancho = (ancho_pagina - _MARGEN * 2) / COLUMNAS
    alto = (alto_pagina - _MARGEN * 2) / FILAS

    indice = 0
    for item in plan:
        for _ in range(int(item["etiquetas"])):
            if indice and indice % ETIQUETAS_POR_HOJA == 0:
                c.showPage()
            posicion = indice % ETIQUETAS_POR_HOJA
            fila = posicion // COLUMNAS
            columna = posicion % COLUMNAS
            x = _MARGEN + columna * ancho
            y = alto_pagina - _MARGEN - (fila + 1) * alto
            _dibujar_etiqueta(c, item, x, y, ancho, alto, nombre_negocio)
            indice += 1

    c.save()
    return buffer.getvalue()
