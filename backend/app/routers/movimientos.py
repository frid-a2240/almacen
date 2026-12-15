import uuid
from datetime import datetime
from io import BytesIO

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.models import MovimientoResguardo, MovimientoFoto, Empleado, Producto, Usuario
from app.schemas.movimiento_resguardo import (
    MovimientoOut, MovimientoCreate, MovimientoUpdate, SalidaMultipleCreate, TraspasoCreate,
)
from app.schemas.historial_numero_economico import HistorialNumeroEconomicoOut
from app.services.uploads import guardar_archivo, guardar_bytes
from app.services.folio import siguiente_folio
from app.services.vale_pdf import generar_vale_pdf
from app.services.numero_economico import conflicto, normalizar
from app.services.resguardo import saldo_actual
from app.services.situacion_herramienta import situacion_actual
from app.services.historial_numero_economico import registrar_cambio, historial_de
from app.deps_auth import usuario_actual, bloquear_solo_consulta

# Herramientas por vale: 6 caben en cada hoja del vale impreso; con más, el
# PDF sale en varias hojas con el mismo folio (ver vale_pdf.py).
MAX_HERRAMIENTAS_VALE = 18

router = APIRouter(prefix="/movimientos", tags=["Control de Resguardo"], dependencies=[Depends(usuario_actual)])


def _nuevo_row_id(db: Session) -> str:
    for _ in range(5):
        candidato = uuid.uuid4().hex[:8]
        if not db.get(MovimientoResguardo, candidato):
            return candidato
    raise HTTPException(500, "No se pudo generar un Row ID único")


def _con_referencias(query):
    """MovimientoOut serializa `descripcion`/`nombre_de_empleado`, propiedades que
    resuelven vía producto_ref/empleado_ref — sin precargarlas, cada fila dispara
    2 consultas propias (N+1) al armar la respuesta: con ~3900 movimientos son
    miles de consultas extra en cada listado."""
    return query.options(
        joinedload(MovimientoResguardo.producto_ref),
        joinedload(MovimientoResguardo.empleado_ref),
        joinedload(MovimientoResguardo.fotos),
    )


@router.get("/", response_model=list[MovimientoOut])
def listar(db: Session = Depends(get_db)):
    return (
        _con_referencias(db.query(MovimientoResguardo))
        .order_by(MovimientoResguardo.fecha_movimiento.desc())
        .all()
    )


@router.get("/reporte-salidas", response_model=list[MovimientoOut])
def reporte_salidas(db: Session = Depends(get_db)):
    """Vista REPORTE DE SALIDAS: bitácora filtrada a movimientos de tipo SALIDA."""
    return (
        _con_referencias(db.query(MovimientoResguardo))
        .filter(MovimientoResguardo.tipo_movimiento == "SALIDA")
        .order_by(MovimientoResguardo.fecha_movimiento.desc())
        .all()
    )


@router.get("/situacion-herramienta")
def situacion_herramienta(numero: str, herramienta: str | None = None, db: Session = Depends(get_db)):
    """Quién tiene HOY la herramienta de una etiqueta NFC (la etiqueta guarda
    lo que se grabó en su momento y puede estar desactualizada). Va antes de
    GET /{row_id} para que "situacion-herramienta" no se tome como un row_id."""
    return situacion_actual(db, numero, herramienta)


@router.get("/{row_id}", response_model=MovimientoOut)
def obtener(row_id: str, db: Session = Depends(get_db)):
    mov = db.get(MovimientoResguardo, row_id)
    if not mov:
        raise HTTPException(404, "Movimiento no encontrado")
    return mov


def _fila_movimiento(
    db: Session, *, empleado: Empleado, producto: Producto, usuario: Usuario,
    fecha_movimiento, numero_de_vale, tipo_movimiento: str, status: str,
    cantidad, numero_economico: str | None, observaciones: str | None,
    id_traspaso: str | None = None, numero_serie: str | None = None,
    creado_en: datetime | None = None,
) -> MovimientoResguardo:
    """Arma UN renglón (una herramienta) del movimiento — reusado tanto por el
    alta de un solo producto (ENTRADA, o edición) como por el vale con varias
    herramientas (POST /salida-multiple), donde se llama una vez por cada
    herramienta pero TODAS comparten el mismo numero_de_vale.

    Hora de inicio (creado_en) y hora de fin (hora_entrega) son ambas
    automáticas — nadie las captura a mano — así que se calculan del mismo
    timestamp del servidor, no de lo que mande el cliente."""
    ahora = creado_en or datetime.now()
    return MovimientoResguardo(
        row_id=_nuevo_row_id(db),
        fecha_movimiento=fecha_movimiento,
        creado_en=ahora,
        hora_entrega=ahora.strftime("%H:%M"),
        numero_de_vale=numero_de_vale,
        tipo_movimiento=tipo_movimiento,
        id_traspaso=id_traspaso,
        id_numero_empleado=empleado.id_numero_empleado,
        empleado_id=empleado.id_numero_empleado,
        nombre_de_empleado_snapshot=empleado.nombre_de_empleado,
        puesto_posicion=empleado.puesto_posicion,
        departamento=empleado.departamento_ref.departamento if empleado.departamento_ref else None,
        jefe_inmediato=empleado.jefe_inmediato,
        # Quien tiene la sesión iniciada al capturar el movimiento es quien
        # entrega la herramienta — se imprime en el vale en automático.
        nombre_usuario_entrega=usuario.nombre,
        status=status,
        codigo_sai_sku=producto.codigo_sai_sku,
        producto_sku=producto.codigo_sai_sku,
        descripcion_snapshot=producto.descripcion,
        udm=producto.udm,
        numero_economico=numero_economico,
        numero_serie=numero_serie,
        clase_familia=producto.clase_familia_ref.clase_familia if producto.clase_familia_ref else None,
        costo_unitario=producto.costo_unitario,
        cantidad=cantidad,
        # Si la herramienta ya tiene foto de referencia (de un resguardo anterior
        # o capturada en su ficha), se reusa aquí para no obligar a retomarla en
        # cada salida — se sobreescribe más abajo si en este vale sí se sube una.
        foto_producto_snapshot=producto.foto_producto,
        observaciones=observaciones,
    )


def _datos_vale(db: Session, mov: MovimientoResguardo) -> dict:
    """Junta los datos de TODAS las herramientas que comparten el mismo vale
    (mismo numero_de_vale + tipo_movimiento + empleado) para armar el PDF —
    reusado al ver/imprimir el vale (GET vale-pdf), al guardarlo solo como
    "Foto Vale de Salida" (_guardar_vale_generado) y al regenerarlo en una
    edición (PUT)."""
    if mov.numero_de_vale:
        hermanos = (
            db.query(MovimientoResguardo)
            .filter(
                MovimientoResguardo.numero_de_vale == mov.numero_de_vale,
                MovimientoResguardo.tipo_movimiento == mov.tipo_movimiento,
                MovimientoResguardo.id_numero_empleado == mov.id_numero_empleado,
            )
            .order_by(MovimientoResguardo.row_id)
            .all()
        )
    else:
        hermanos = [mov]

    return {
        "fecha_movimiento": mov.fecha_movimiento,
        "creado_en": mov.creado_en,
        "hora_entrega": mov.hora_entrega,
        "numero_de_vale": mov.numero_de_vale,
        "id_numero_empleado": mov.id_numero_empleado,
        "nombre_de_empleado": mov.nombre_de_empleado,
        "puesto_posicion": mov.puesto_posicion,
        "departamento": mov.departamento,
        "jefe_inmediato": mov.jefe_inmediato,
        "nombre_usuario_entrega": mov.nombre_usuario_entrega,
        "herramientas": [
            {
                "cantidad": h.cantidad,
                "numero_economico": h.numero_economico,
                "descripcion": h.descripcion,
            }
            for h in hermanos
        ],
    }, hermanos


def _guardar_vale_generado(db: Session, filas: list[MovimientoResguardo]) -> None:
    """Genera el PDF del vale (el mismo que se manda a imprimir) y lo guarda
    como "Foto Vale de Salida" de cada renglón que comparte el folio — ya no
    hace falta que alguien lo fotografíe a mano, el campo se llena solo con
    el vale que realmente se imprimió."""
    if not filas:
        return
    datos, hermanos = _datos_vale(db, filas[0])
    contenido = generar_vale_pdf(datos)
    for fila in hermanos:
        fila.foto_vale_de_salida = guardar_bytes(
            contenido, "CONTROL_DE_RESGUARDO", fila.row_id, "FOTO_VALE_DE_SALIDA", ".pdf",
        )
    db.commit()


def _validar_duplicados(
    db: Session, *, empleado: Empleado, items: list[tuple[Producto, str | None]], confirmar_duplicado: bool,
) -> list[str | None]:
    """Regresa el número económico con el que queda cada renglón de un vale de
    SALIDA nuevo. Un número repetido NO se rechaza (el aviso se ve en el
    formulario mientras se escribe); si el empleado ya tiene esa herramienta
    se rechaza con 409 hasta que confirme."""
    numeros, usados, ya_tiene = [], set(), []
    for producto, capturado in items:
        sku = producto.codigo_sai_sku
        numero = (capturado or "").strip() or None
        if not numero:
            # En blanco se toma el de la ficha, salvo que esa pieza ya esté
            # entregada: entonces esta es otra y no debe heredar su número.
            numero = producto.numero_economico
            if conflicto(db, numero, sku, en_vale=True) or normalizar(numero) in usados:
                numero = None
        if normalizar(numero):
            usados.add(normalizar(numero))
        numeros.append(numero)
        if saldo_actual(db, empleado.id_numero_empleado, sku) > 0:
            ya_tiene.append(producto.descripcion)

    if ya_tiene and not confirmar_duplicado:
        lista = ", ".join(dict.fromkeys(ya_tiene))
        raise HTTPException(409, f"{empleado.nombre_de_empleado} ya tiene a su resguardo: {lista}. ¿Desea asignar otra?")
    return numeros


def _sincronizar_numero_economico(db: Session, producto: Producto, numero_economico: str | None) -> None:
    """El primer número real capturado en un vale queda como el de la ficha,
    sin pisar uno que ya tuviera ni copiar uno que es de otra herramienta."""
    if not normalizar(numero_economico) or normalizar(producto.numero_economico):
        return
    if conflicto(db, numero_economico, producto.codigo_sai_sku, en_vale=False):
        return
    producto.numero_economico = numero_economico.strip()


@router.post("/", response_model=MovimientoOut, status_code=201)
def crear(
    datos: MovimientoCreate, db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual), _=Depends(bloquear_solo_consulta),
):
    if datos.tipo_movimiento not in ("SALIDA", "ENTRADA"):
        raise HTTPException(422, "tipo_movimiento debe ser SALIDA o ENTRADA")

    empleado = db.get(Empleado, datos.id_numero_empleado)
    producto = db.get(Producto, datos.codigo_sai_sku)
    if not empleado:
        raise HTTPException(404, "Empleado no encontrado")
    if not producto:
        raise HTTPException(404, "Producto no encontrado")

    numero_economico = datos.numero_economico or producto.numero_economico
    if datos.tipo_movimiento == "SALIDA":
        [numero_economico] = _validar_duplicados(
            db, empleado=empleado, items=[(producto, datos.numero_economico)],
            confirmar_duplicado=datos.confirmar_duplicado,
        )
        _sincronizar_numero_economico(db, producto, numero_economico)

    # El folio del vale electrónico se asigna solo (consecutivo) cuando es una
    # SALIDA nueva y no se mandó uno a mano — así el vale sale listo para
    # imprimir sin que nadie tenga que capturarlo.
    numero_de_vale = datos.numero_de_vale
    if not numero_de_vale and datos.tipo_movimiento == "SALIDA":
        numero_de_vale = siguiente_folio(db)

    mov = _fila_movimiento(
        db, empleado=empleado, producto=producto, usuario=usuario,
        fecha_movimiento=datos.fecha_movimiento, numero_de_vale=numero_de_vale,
        tipo_movimiento=datos.tipo_movimiento, status=datos.status,
        cantidad=datos.cantidad, numero_economico=numero_economico,
        numero_serie=datos.numero_serie, observaciones=datos.observaciones,
    )
    db.add(mov)
    db.commit()
    db.refresh(mov)
    if mov.tipo_movimiento == "SALIDA":
        _guardar_vale_generado(db, [mov])
        db.refresh(mov)
    return mov


@router.post("/salida-multiple", response_model=list[MovimientoOut], status_code=201)
def crear_salida_multiple(
    datos: SalidaMultipleCreate, db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual), _=Depends(bloquear_solo_consulta),
):
    """Un solo vale (un solo folio) con varias herramientas (hasta MAX_HERRAMIENTAS_VALE) — cada
    herramienta queda como su propio renglón en la base de datos (igual que
    siempre, para no romper el cálculo de stock ni los reportes), pero todos
    comparten el mismo numero_de_vale, así que /vale-pdf los imprime juntos."""
    if not (1 <= len(datos.items) <= MAX_HERRAMIENTAS_VALE):
        raise HTTPException(422, f"Un vale debe tener entre 1 y {MAX_HERRAMIENTAS_VALE} herramientas")

    empleado = db.get(Empleado, datos.id_numero_empleado)
    if not empleado:
        raise HTTPException(404, "Empleado no encontrado")

    productos = {}
    for item in datos.items:
        if item.codigo_sai_sku not in productos:
            producto = db.get(Producto, item.codigo_sai_sku)
            if not producto:
                raise HTTPException(404, f"Producto no encontrado: {item.codigo_sai_sku}")
            productos[item.codigo_sai_sku] = producto

    numeros = _validar_duplicados(
        db, empleado=empleado,
        items=[(productos[item.codigo_sai_sku], item.numero_economico) for item in datos.items],
        confirmar_duplicado=datos.confirmar_duplicado,
    )
    for item, numero in zip(datos.items, numeros):
        _sincronizar_numero_economico(db, productos[item.codigo_sai_sku], numero)

    numero_de_vale = siguiente_folio(db)
    ahora = datetime.now()
    filas = [
        _fila_movimiento(
            db, empleado=empleado, producto=productos[item.codigo_sai_sku], usuario=usuario,
            fecha_movimiento=datos.fecha_movimiento, numero_de_vale=numero_de_vale,
            tipo_movimiento="SALIDA", status=datos.status,
            cantidad=item.cantidad, numero_economico=numero,
            numero_serie=item.numero_serie, observaciones=datos.observaciones,
            creado_en=ahora,
        )
        for item, numero in zip(datos.items, numeros)
    ]
    db.add_all(filas)
    db.commit()
    for fila in filas:
        db.refresh(fila)
    _guardar_vale_generado(db, filas)
    for fila in filas:
        db.refresh(fila)
    return filas


@router.post("/traspaso", response_model=MovimientoOut, status_code=201)
def traspaso(
    datos: TraspasoCreate, db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual), _=Depends(bloquear_solo_consulta),
):
    """Mueve una herramienta de quien la tiene actualmente a otro empleado sin
    pasar por "devolver y volver a capturar": se cierra el saldo de quien la
    entrega con un ENTRADA y se abre uno nuevo —folio nuevo, vale nuevo para
    imprimir— para quien la recibe."""
    origen_mov = db.get(MovimientoResguardo, datos.row_id_origen)
    if not origen_mov:
        raise HTTPException(404, "Movimiento de origen no encontrado")
    if origen_mov.tipo_movimiento != "SALIDA":
        raise HTTPException(422, "Solo se puede traspasar una herramienta que está en resguardo (SALIDA)")

    sku = origen_mov.producto_sku or origen_mov.codigo_sai_sku
    empleado_origen = db.get(Empleado, origen_mov.id_numero_empleado)
    empleado_destino = db.get(Empleado, datos.id_numero_empleado_destino)
    producto = db.get(Producto, sku) if sku else None
    if not empleado_origen or not empleado_destino:
        raise HTTPException(404, "Empleado no encontrado")
    if not producto:
        raise HTTPException(404, "Producto no encontrado")
    if empleado_origen.id_numero_empleado == empleado_destino.id_numero_empleado:
        raise HTTPException(422, "El empleado de origen y destino no pueden ser el mismo")

    saldo = saldo_actual(db, empleado_origen.id_numero_empleado, sku)
    cantidad = datos.cantidad if datos.cantidad is not None else saldo
    if cantidad <= 0 or cantidad > saldo:
        raise HTTPException(422, f"Cantidad inválida: {empleado_origen.nombre_de_empleado} solo tiene {saldo} en resguardo")

    obs_origen = f"Traspaso a {empleado_destino.nombre_de_empleado} ({empleado_destino.id_numero_empleado})"
    obs_destino = f"Traspaso de {empleado_origen.nombre_de_empleado} ({empleado_origen.id_numero_empleado})"
    if datos.observaciones:
        obs_origen = f"{obs_origen} — {datos.observaciones}"
        obs_destino = f"{obs_destino} — {datos.observaciones}"

    # Mismo id_traspaso en los dos renglones — así se reconstruyen como UN
    # solo evento (quién entrega + quién recibe) sin depender de adivinar por
    # fecha/observaciones.
    id_traspaso = uuid.uuid4().hex[:8]
    fila_origen = _fila_movimiento(
        db, empleado=empleado_origen, producto=producto, usuario=usuario,
        fecha_movimiento=datos.fecha_movimiento, numero_de_vale=None,
        tipo_movimiento="ENTRADA", status="ACTIVO",
        cantidad=cantidad, numero_economico=origen_mov.numero_economico,
        numero_serie=origen_mov.numero_serie,
        observaciones=obs_origen, id_traspaso=id_traspaso,
    )
    fila_destino = _fila_movimiento(
        db, empleado=empleado_destino, producto=producto, usuario=usuario,
        fecha_movimiento=datos.fecha_movimiento, numero_de_vale=siguiente_folio(db),
        tipo_movimiento="SALIDA", status="ACTIVO",
        cantidad=cantidad, numero_economico=origen_mov.numero_economico,
        numero_serie=origen_mov.numero_serie,
        observaciones=obs_destino, id_traspaso=id_traspaso,
    )
    db.add_all([fila_origen, fila_destino])
    db.commit()
    db.refresh(fila_destino)
    _guardar_vale_generado(db, [fila_destino])
    db.refresh(fila_destino)
    return fila_destino


@router.get("/{row_id}/vale-pdf")
def vale_pdf(row_id: str, db: Session = Depends(get_db), _=Depends(bloquear_solo_consulta)):
    """No es un Excel — a un usuario de solo consulta se le bloquea (ver
    bloquear_solo_consulta): el vale es "imprimir", no "consultar"."""
    mov = db.get(MovimientoResguardo, row_id)
    if not mov:
        raise HTTPException(404, "Movimiento no encontrado")

    datos, _ = _datos_vale(db, mov)
    contenido = generar_vale_pdf(datos)

    nombre_archivo = f"vale_{mov.numero_de_vale or mov.row_id}.pdf"
    return StreamingResponse(
        BytesIO(contenido),
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{nombre_archivo}"'},
    )


@router.put("/{row_id}", response_model=MovimientoOut)
def actualizar(
    row_id: str, datos: MovimientoUpdate, db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual), _=Depends(bloquear_solo_consulta),
):
    mov = db.get(MovimientoResguardo, row_id)
    if not mov:
        raise HTTPException(404, "Movimiento no encontrado")

    cambios = datos.model_dump(exclude_unset=True)
    # En un vale de SALIDA, editar solo debe poder corregir lo que se
    # reimprime en el vale (nombre de quien entrega, número económico, número
    # de serie, cantidad) y su firma (subida aparte, ver POST .../firma) — el
    # resto del vale (folio, herramienta, empleado que recibe) no se toca
    # desde aquí; para mover la herramienta a otra persona está el traspaso.
    if mov.tipo_movimiento == "SALIDA":
        cambios = {k: v for k, v in cambios.items() if k in ("nombre_usuario_entrega", "numero_economico", "numero_serie", "cantidad")}

    if "cantidad" in cambios and (cambios["cantidad"] is None or cambios["cantidad"] <= 0):
        raise HTTPException(422, "La cantidad debe ser mayor a 0")

    if "numero_economico" in cambios and cambios["numero_economico"] != mov.numero_economico:
        if mov.tipo_movimiento == "SALIDA" and mov.producto_ref and normalizar(cambios["numero_economico"]) != normalizar(mov.numero_economico):
            _sincronizar_numero_economico(db, mov.producto_ref, cambios["numero_economico"])
        registrar_cambio(
            db, entidad_tipo="movimiento", entidad_id=mov.row_id,
            anterior=mov.numero_economico, nuevo=cambios["numero_economico"],
            usuario_nombre=usuario.nombre,
        )

    for campo, valor in cambios.items():
        setattr(mov, campo, valor)
    db.commit()
    db.refresh(mov)

    # Cantidad se imprime en el vale y afecta el stock/saldo de resguardo
    # (ver stock.py y resguardo.py, que suman directo de MovimientoResguardo.
    # cantidad) — al cambiarla aquí no hace falta tocar nada más, ambos ya
    # leen el valor vigente en cada consulta.
    if mov.tipo_movimiento == "SALIDA" and cambios.keys() & {"nombre_usuario_entrega", "numero_economico", "cantidad"}:
        _guardar_vale_generado(db, [mov])
        db.refresh(mov)
    return mov


@router.get("/{row_id}/historial-numero-economico", response_model=list[HistorialNumeroEconomicoOut])
def historial_numero_economico(row_id: str, db: Session = Depends(get_db)):
    return historial_de(db, entidad_tipo="movimiento", entidad_id=row_id)


@router.delete("/{row_id}", status_code=204)
def eliminar(row_id: str, db: Session = Depends(get_db), _=Depends(bloquear_solo_consulta)):
    mov = db.get(MovimientoResguardo, row_id)
    if not mov:
        raise HTTPException(404, "Movimiento no encontrado")
    db.delete(mov)
    db.commit()


def _subir(row_id: str, db: Session, archivo: UploadFile, columna_db: str, columna_archivo: str) -> MovimientoOut:
    mov = db.get(MovimientoResguardo, row_id)
    if not mov:
        raise HTTPException(404, "Movimiento no encontrado")
    ruta = guardar_archivo(archivo, "CONTROL_DE_RESGUARDO", row_id, columna_archivo)
    setattr(mov, columna_db, ruta)
    db.commit()
    db.refresh(mov)
    return mov


@router.post("/{row_id}/foto-vale", response_model=MovimientoOut)
def subir_foto_vale(row_id: str, archivo: UploadFile = File(...), db: Session = Depends(get_db), _=Depends(bloquear_solo_consulta)):
    return _subir(row_id, db, archivo, "foto_vale_de_salida", "FOTO_VALE_DE_SALIDA")


@router.post("/{row_id}/foto-producto", response_model=MovimientoOut)
def subir_foto_producto(row_id: str, archivo: UploadFile = File(...), db: Session = Depends(get_db), _=Depends(bloquear_solo_consulta)):
    mov = _subir(row_id, db, archivo, "foto_producto_snapshot", "FOTO_PRODUCTO")
    # Primera foto real de esta herramienta: queda también como su foto de
    # referencia, para que la próxima salida ya no la pida de nuevo (no se
    # sobreescribe si el producto ya tenía una).
    if mov.producto_ref is not None and not mov.producto_ref.foto_producto:
        mov.producto_ref.foto_producto = mov.foto_producto_snapshot
        db.commit()
        db.refresh(mov)
    return mov


@router.post("/{row_id}/foto-numero-serie", response_model=MovimientoOut)
def subir_foto_numero_serie(row_id: str, archivo: UploadFile = File(...), db: Session = Depends(get_db), _=Depends(bloquear_solo_consulta)):
    return _subir(row_id, db, archivo, "foto_numero_serie", "FOTO_NUMERO_SERIE")


@router.post("/{row_id}/firma", response_model=MovimientoOut)
def subir_firma(row_id: str, archivo: UploadFile = File(...), db: Session = Depends(get_db), _=Depends(bloquear_solo_consulta)):
    return _subir(row_id, db, archivo, "firma_recibido_conformidad", "FIRMA_DE_RECIBIDO_Y_CONFORMIDAD")


@router.post("/{row_id}/fotos", response_model=MovimientoOut)
def agregar_foto(row_id: str, archivo: UploadFile = File(...), db: Session = Depends(get_db), _=Depends(bloquear_solo_consulta)):
    """Fotos adicionales de la herramienta — número libre, no las 2 fijas
    (Foto Producto/Foto # Numero Serie): sirve para cuando hace falta más de
    una (varios ángulos, detalle de un daño, etc.)."""
    mov = db.get(MovimientoResguardo, row_id)
    if not mov:
        raise HTTPException(404, "Movimiento no encontrado")
    orden = len(mov.fotos)
    ruta = guardar_archivo(archivo, "CONTROL_DE_RESGUARDO", f"{row_id}_{orden}", "FOTO_EXTRA")
    mov.fotos.append(MovimientoFoto(orden=orden, foto=ruta))
    db.commit()
    db.refresh(mov)
    return mov


@router.delete("/{row_id}/fotos/{foto_id}", response_model=MovimientoOut)
def quitar_foto(row_id: str, foto_id: int, db: Session = Depends(get_db), _=Depends(bloquear_solo_consulta)):
    foto = db.query(MovimientoFoto).filter(MovimientoFoto.id == foto_id, MovimientoFoto.row_id == row_id).first()
    if not foto:
        raise HTTPException(404, "Foto no encontrada")
    db.delete(foto)
    db.commit()
    mov = db.get(MovimientoResguardo, row_id)
    db.refresh(mov)
    return mov
