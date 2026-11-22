"""Recepción de mercancía de proveedores: verificación y carga controlada."""
import re

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Header,
    HTTPException,
    Response,
    UploadFile,
)
from sqlalchemy.exc import IntegrityError

from Backend.db.database import get_db
from Backend.routers.auth import requiere_modulo, verificar_token
from Backend.routers.productos import MAX_IMPORT_BYTES
from Backend.security import limitar
from Backend.services.recepciones import (
    PLANTILLA_RECEPCION,
    confirmar_recepcion,
    leer_csv,
    solo_reporte,
    validar_recepcion,
)

router = APIRouter(
    prefix="/recepciones",
    tags=["Recepciones"],
    dependencies=[Depends(requiere_modulo("contabilidad"))],
)

_CLAVE = re.compile(r"[A-Za-z0-9_-]{8,64}")


def _validar_clave(clave: str | None) -> str | None:
    if not clave:
        return None
    limpio = clave.strip()
    if not _CLAVE.fullmatch(limpio):
        raise HTTPException(status_code=400, detail="Idempotency-Key inválida")
    return limpio


async def _leer_archivo(archivo: UploadFile) -> tuple[list[dict], dict[str, str]]:
    contenido = await archivo.read()
    if not contenido:
        raise HTTPException(status_code=400, detail="El archivo CSV está vacío")
    if len(contenido) > MAX_IMPORT_BYTES:
        raise HTTPException(status_code=413, detail="El CSV supera el límite de 5 MB")
    try:
        return leer_csv(contenido)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


def _datos_proveedor(
    nombre: str | None,
    contacto: str | None,
    email: str | None,
    telefono: str | None,
) -> dict | None:
    if not nombre:
        return None
    return {
        "nombre": nombre,
        "contacto": contacto or None,
        "email": email or None,
        "telefono": telefono or None,
        "activo": True,
    }


@router.get("/plantilla")
def descargar_plantilla(_: int = Depends(verificar_token)):
    return Response(
        content="\ufeff" + PLANTILLA_RECEPCION,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="recepcion_proveedor.csv"'},
    )


@router.post(
    "/verificar",
    dependencies=[Depends(limitar(20, 60, "recepciones-verificar"))],
)
async def verificar(
    archivo: UploadFile = File(...),
    proveedor_id: int | None = Form(default=None),
    permitir_nuevas_categorias: bool = Form(default=False),
    actualizar_precios: bool = Form(default=True),
    usuario_id: int = Depends(verificar_token),
):
    """Solo lectura: valida el CSV y devuelve el reporte de filas fallidas."""
    filas, mapa = await _leer_archivo(archivo)
    _ = proveedor_id  # se valida en la confirmación; aquí es informativo
    with get_db() as session:
        informe = validar_recepcion(
            session,
            usuario_id,
            filas,
            mapa,
            permitir_nuevas_categorias=permitir_nuevas_categorias,
            actualizar_precios=actualizar_precios,
        )
    return solo_reporte(informe)


@router.post(
    "/confirmar",
    dependencies=[Depends(limitar(5, 300, "recepciones-confirmar"))],
)
async def confirmar(
    archivo: UploadFile = File(...),
    proveedor_id: int | None = Form(default=None),
    proveedor_nombre: str | None = Form(default=None),
    proveedor_contacto: str | None = Form(default=None),
    proveedor_email: str | None = Form(default=None),
    proveedor_telefono: str | None = Form(default=None),
    permitir_nuevas_categorias: bool = Form(default=False),
    actualizar_precios: bool = Form(default=True),
    nota: str | None = Form(default=None),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    usuario_id: int = Depends(verificar_token),
):
    clave = _validar_clave(idempotency_key)
    filas, mapa = await _leer_archivo(archivo)

    with get_db() as session:
        try:
            resultado = confirmar_recepcion(
                session,
                usuario_id,
                filas,
                mapa,
                proveedor_id,
                _datos_proveedor(
                    proveedor_nombre,
                    proveedor_contacto,
                    proveedor_email,
                    proveedor_telefono,
                ),
                permitir_nuevas_categorias,
                actualizar_precios,
                nota,
                clave,
            )
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        except IntegrityError as error:
            raise HTTPException(
                status_code=409,
                detail="No se pudo completar la recepción; intenta de nuevo",
            ) from error
    return resultado
