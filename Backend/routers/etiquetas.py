"""Hojas de etiquetas con código de barras para los productos."""
import json
import math

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import FileResponse

from Backend.auditoria import registrar_evento
from Backend.db.database import get_db
from Backend.db.models import EtiquetaPdf, Producto, Usuario
from Backend.models.schema import EtiquetaSolicitud
from Backend.routers.auth import requiere_admin, verificar_token
from Backend.security import limitar
from Backend.services.etiquetas import (
    ETIQUETAS_POR_HOJA,
    MAX_ETIQUETAS,
    asegurar_codigos,
    construir_plan,
    generar_pdf_etiquetas,
    guardar_hoja,
    ruta_segura,
)
from Backend.tiempo import ZONA_POR_DEFECTO

router = APIRouter(prefix="/etiquetas", tags=["Etiquetas"])

_DEPENDENCIAS = [
    Depends(requiere_admin),
    Depends(limitar(10, 60, "etiquetas")),
]


def _productos_de(session, usuario_id: int, datos: EtiquetaSolicitud) -> list[Producto]:
    consulta = session.query(Producto).filter(Producto.usuario_id == usuario_id)

    if datos.modo == "productos":
        if not datos.producto_ids:
            raise HTTPException(status_code=400, detail="Selecciona al menos un producto")
        encontrados = consulta.filter(Producto.id.in_(datos.producto_ids)).all()
        por_id = {p.id: p for p in encontrados}
        productos = [por_id[i] for i in datos.producto_ids if i in por_id]
    elif datos.modo == "categoria":
        if not datos.categoria:
            raise HTTPException(status_code=400, detail="Selecciona una categoría")
        productos = consulta.filter(Producto.categoria == datos.categoria).order_by(
            Producto.nombre
        ).all()
    else:
        productos = consulta.order_by(Producto.nombre).all()

    if not productos:
        raise HTTPException(status_code=400, detail="No hay productos para etiquetar")
    return productos


def _config_negocio(session, usuario_id: int) -> tuple[str, str]:
    fila = session.query(Usuario.nombre_negocio, Usuario.zona_horaria).filter(
        Usuario.id == usuario_id
    ).first()
    if not fila:
        return "", ZONA_POR_DEFECTO
    return fila[0] or "", fila[1] or ZONA_POR_DEFECTO


def _serializar_hoja(hoja: EtiquetaPdf) -> dict:
    detalle = []
    if hoja.detalle:
        try:
            detalle = json.loads(hoja.detalle)
        except (TypeError, ValueError):
            detalle = []
    return {
        "id": hoja.id,
        "nombre_archivo": hoja.nombre_archivo,
        "total_etiquetas": hoja.total_etiquetas,
        "hojas": hoja.hojas,
        "total_productos": hoja.total_productos,
        "detalle": detalle,
        "creado_en": hoja.creado_en.isoformat() if hoja.creado_en else None,
    }


def _hoja_de(session, hoja_id: int, usuario_id: int) -> EtiquetaPdf:
    hoja = session.query(EtiquetaPdf).filter(
        EtiquetaPdf.id == hoja_id,
        EtiquetaPdf.usuario_id == usuario_id,
    ).first()
    if not hoja:
        raise HTTPException(status_code=404, detail="Hoja de etiquetas no encontrada")
    return hoja


@router.post("/verificar", dependencies=_DEPENDENCIAS)
def verificar_etiquetas(
    datos: EtiquetaSolicitud,
    usuario_id: int = Depends(verificar_token),
):
    """Vista previa del trabajo: no escribe códigos ni genera archivos."""
    with get_db() as session:
        productos = _productos_de(session, usuario_id, datos)
        try:
            plan, avisos = construir_plan(productos, datos.cantidades)
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

        total = sum(item["etiquetas"] for item in plan)
        return {
            "total_etiquetas": total,
            "hojas": math.ceil(total / ETIQUETAS_POR_HOJA),
            "por_hoja": ETIQUETAS_POR_HOJA,
            "maximo": MAX_ETIQUETAS,
            "productos": plan,
            "advertencias": avisos,
        }


@router.post("/generar", dependencies=_DEPENDENCIAS)
def generar_etiquetas(
    datos: EtiquetaSolicitud,
    usuario_id: int = Depends(verificar_token),
):
    with get_db() as session:
        productos = _productos_de(session, usuario_id, datos)
        try:
            construir_plan(productos, datos.cantidades)
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

        asegurar_codigos(session, usuario_id, productos)
        try:
            plan, _ = construir_plan(productos, datos.cantidades)
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

        nombre_negocio, zona_horaria = _config_negocio(session, usuario_id)
        total = sum(item["etiquetas"] for item in plan)
        pdf = generar_pdf_etiquetas(plan, nombre_negocio)
        hoja = guardar_hoja(
            session, usuario_id, pdf, plan, nombre_negocio, zona_horaria
        )
        registrar_evento(
            session, usuario_id, "etiquetas_generadas", "etiqueta_pdf", hoja.id,
            f"{total} etiquetas de {len(plan)} productos · {hoja.nombre_archivo}",
        )

    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="etiquetas.pdf"'},
    )


@router.get("/", dependencies=[Depends(requiere_admin)])
def listar_etiquetas(
    usuario_id: int = Depends(verificar_token),
    limite: int = Query(default=100, ge=1, le=500),
):
    with get_db() as session:
        hojas = session.query(EtiquetaPdf).filter(
            EtiquetaPdf.usuario_id == usuario_id
        ).order_by(EtiquetaPdf.creado_en.desc(), EtiquetaPdf.id.desc()).limit(limite).all()
        return [_serializar_hoja(h) for h in hojas]


@router.get("/{hoja_id}", dependencies=[Depends(requiere_admin)])
def ver_etiqueta(hoja_id: int, usuario_id: int = Depends(verificar_token)):
    """Sirve el PDF para visualizarlo en el navegador."""
    with get_db() as session:
        hoja = _hoja_de(session, hoja_id, usuario_id)
        ruta = ruta_segura(hoja)
        nombre = hoja.nombre_archivo
    if not ruta:
        raise HTTPException(status_code=404, detail="El archivo ya no está disponible")
    return FileResponse(
        ruta,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{nombre}"'},
    )


@router.get("/{hoja_id}/descargar", dependencies=[Depends(requiere_admin)])
def descargar_etiqueta(hoja_id: int, usuario_id: int = Depends(verificar_token)):
    with get_db() as session:
        hoja = _hoja_de(session, hoja_id, usuario_id)
        ruta = ruta_segura(hoja)
        nombre = hoja.nombre_archivo
    if not ruta:
        raise HTTPException(status_code=404, detail="El archivo ya no está disponible")
    return FileResponse(ruta, media_type="application/pdf", filename=nombre)
