import re
import unicodedata

from sqlalchemy import case, func
from sqlalchemy.orm import Session

from app.models import BajaHerramientaItem, MovimientoResguardo
from app.services.numero_economico import normalizar
from app.services.resguardo import saldo_actual


def clave(numero: str | None) -> str | None:
    """Número económico sin guiones, puntos ni espacios: en los vales la
    misma pieza aparece como "MC-4.5-01", "Mc.4.5.01" o "MC-45-01"."""
    if not normalizar(numero):
        return None
    return re.sub(r"[^A-Z0-9]", "", numero.upper()) or None


def _clave_sql(columna):
    return func.regexp_replace(func.upper(columna), "[^A-Z0-9]", "", "g")


def _simple(texto: str | None) -> str:
    sin_acentos = unicodedata.normalize("NFD", texto or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Z0-9]", "", sin_acentos.upper())


def situacion_actual(db: Session, numero: str, herramienta: str | None = None) -> dict:
    """Quién tiene HOY la herramienta con ese número económico, según los
    vales (la etiqueta NFC guarda lo que se grabó en su momento y puede estar
    vieja). `herramienta` (la descripción grabada en la etiqueta) sirve para
    desempatar si el mismo número aparece en vales de más de un producto."""
    llave = clave(numero)
    if not llave:
        return {"encontrada": False}

    m = MovimientoResguardo
    sku = func.coalesce(m.producto_sku, m.codigo_sai_sku)
    movimientos = (
        db.query(m)
        .filter(_clave_sql(m.numero_economico) == llave)
        # Los vales viejos no tienen hora: el mismo día, primero se entrega
        # y luego se devuelve.
        .order_by(
            m.fecha_movimiento, m.creado_en.nulls_first(),
            case((m.tipo_movimiento == "SALIDA", 0), else_=1), m.row_id,
        )
        .all()
    )
    if not movimientos:
        return {"encontrada": False}

    por_sku: dict[str, list] = {}
    for mov in movimientos:
        por_sku.setdefault(mov.producto_sku or mov.codigo_sai_sku, []).append(mov)
    candidatos = list(por_sku)
    if len(candidatos) > 1 and herramienta:
        iguales = [s for s in candidatos if _simple(por_sku[s][-1].descripcion) == _simple(herramienta)]
        candidatos = iguales or candidatos
    # Si sigue habiendo varios, el que se movió más recientemente.
    elegido = max(candidatos, key=lambda s: (por_sku[s][-1].fecha_movimiento, por_sku[s][-1].row_id))
    lista = por_sku[elegido]

    base = {"encontrada": True, "sku": elegido, "descripcion": lista[-1].descripcion}

    b = BajaHerramientaItem
    baja = db.query(b).filter(b.producto_sku == elegido, _clave_sql(b.numero_economico) == llave).first()
    if baja:
        return {
            **base, "estado": "BAJA",
            "baja_folio": baja.baja.folio if baja.baja else None,
            "fecha": baja.baja.fecha if baja.baja else None,
        }

    vigente = None
    for mov in lista:
        if mov.tipo_movimiento == "SALIDA":
            vigente = mov
        elif mov.tipo_movimiento == "ENTRADA" and vigente and mov.empleado_id == vigente.empleado_id:
            vigente = None
    # Muchas devoluciones se capturan sin número económico: si el empleado ya
    # no tiene nada de ese producto, la pieza ya regresó.
    if vigente and saldo_actual(db, vigente.empleado_id, elegido) <= 0:
        vigente = None
    if not vigente:
        return {**base, "estado": "EN ALMACÉN"}
    return {
        **base,
        "estado": "ASIGNADA",
        "empleado_id": vigente.empleado_id,
        "empleado_nombre": vigente.nombre_de_empleado,
        "numero_de_vale": vigente.numero_de_vale,
        "fecha": vigente.fecha_movimiento,
        "vale_row_id": vigente.row_id,
    }
