"""Reporte de Incidencia de Herramienta (SGC-FORM-PAÑ-PAÑ-001 R1): mismo
criterio que vale_pdf.py/baja_pdf.py — se escribe encima del PDF real de la
plantilla (backend/app/templates/incidencia_herramienta.pdf) en vez de
recrear el diseño a mano.

La plantilla salió de exportar a PDF, con Excel, la hoja "BASE PROT" del
Excel oficial ("formatos/SGC-FORM-PAÑ-PAÑ-001 Formato de incidencia de
Herramienta R1.xlsx"), con la celda del folio de muestra (G3:H3, "No.
000001") vaciada antes de exportar. Se hace una sola vez, no en cada request.

El R1 trae 3 renglones de herramientas, 2 cuadros "IMAGEN DE LA HERRAMIENTA
REPORTADA", unas 10 líneas para la descripción y la sección "Información
de la resolución" (¿procede el cobro?, Recursos Humanos, Gerencia), que se
llena a mano. Si hay más de 3 herramientas o la descripción no cabe, sale el
MISMO formato otra vez (hoja 2, 3…), cada una con su encabezado, sus
herramientas y sus fotos; las firmas y la resolución solo en la última.

Coordenadas medidas en la plantilla (pdfminer + render con pypdfium2);
"top" es la distancia desde el borde de arriba de la hoja Carta, en puntos.
"""
from datetime import date
from decimal import Decimal
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps
from pypdf import PdfReader, PdfWriter, Transformation
from reportlab import rl_config
from reportlab.lib.colors import black, white, HexColor
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from app.config import settings
from app.services.uploads import UPLOAD_ROOT

# Fotos en binario dentro del PDF (por default reportlab las pasa a texto
# ASCII85: más lento y ~25% más pesado).
rl_config.useA85 = 0

_PLANTILLA = Path(__file__).resolve().parent.parent / "templates" / "incidencia_herramienta.pdf"
_ANCHO_PAGINA, _ALTO_PAGINA = 612.0, 792.0
_ROJO_FOLIO = HexColor("#C00000")

# El contenido de la plantilla ocupa x=81.3..559.5 y top=94.5..766.0 de la
# hoja Carta y se ve chico al imprimir: se agranda la hoja completa (plantilla
# + lo escrito encima), recentrada con márgenes parejos.
_ESCALA = 1.0938
_ESCALA_TX = -44.82
_ESCALA_TY = 1.26

# Tabla de herramientas: 3 renglones.
_FILAS = (274.7, 288.6, 302.6)
_ALTO_FILA = 13.95
_COL_CANTIDAD_X = 102.0
_COL_ECONOMICO_X = 154.7
_COL_DESCRIPCION_X = 191.0
_COL_DESCRIPCION_ANCHO = 146.0
_COL_ESTADO_X = 381.0
_COL_VALOR_X = 469.8

# Cuadros "IMAGEN DE LA HERRAMIENTA REPORTADA": (x0, x1, top, bottom).
_CUADROS_FOTO = ((148.5, 252.5, 316.5, 390.8), (329.2, 431.8, 316.5, 390.8))
# Ancho de la tabla: con 3 fotos se reparten los cuadros en todo este espacio.
_ZONA_FOTOS_X0, _ZONA_FOTOS_X1 = 82.2, 518.4

# Firmas + "Información de la resolución" (debajo de la descripción): se
# tapan en todas las hojas menos la última.
_ZONA_FIRMAS_TOP, _ZONA_FIRMAS_BOTTOM = 523.0, 673.0
_ZONA_FIRMAS_X0, _ZONA_FIRMAS_X1 = 79.0, 522.0

# Casillas de "MARCAR EL TIPO DE INCIDENTE": centro de cada cuadrito.
_CHECKS = {
    "ROBO": (412.3, 195.3),
    "EXTRAVIO": (412.3, 210.3),
    "CAIDA AL MAR": (412.3, 233.3),
    "NEGLIGENCIA": (412.3, 248.0),
    "APLASTAMIENTO": (503.7, 196.3),
    "CONATO DE INCENDIO": (502.7, 211.2),
    "AUSENTISMO": (503.7, 233.7),
    "ACCIDENTE": (503.7, 248.7),
}

# Descripción del evento: 10 renglones punteados.
_DESC_PRIMERA_BASE = 416.8
_DESC_INTERLINEA = 11.15
_DESC_RENGLONES = 10
_DESC_X = 84.5
_DESC_ANCHO = 431.0


def _y(top):
    return _ALTO_PAGINA - top


def _fecha_str(f):
    return f.strftime("%d/%m/%Y") if isinstance(f, date) else (f or "")


def _cantidad_str(c):
    if c is None:
        return ""
    if isinstance(c, Decimal) and c == c.to_integral_value():
        return str(int(c))
    return str(c)


def _texto(c, x, top, texto, size=8, max_width=None, size_min=None, bold=False, center=False):
    if texto in (None, ""):
        return
    fuente = "Helvetica-Bold" if bold else "Helvetica"
    texto = str(texto)
    if max_width:
        tam = size
        while size_min and tam > size_min and c.stringWidth(texto, fuente, tam) > max_width:
            tam -= 0.2
        size = tam
        while texto and c.stringWidth(texto, fuente, size) > max_width:
            texto = texto[:-1]
    c.setFont(fuente, size)
    if center:
        c.drawCentredString(x, _y(top), texto)
    else:
        c.drawString(x, _y(top), texto)


def _envolver(c, texto, size, max_width, fuente="Helvetica"):
    lineas = []
    for parrafo in (texto or "").splitlines() or [""]:
        actual = ""
        for palabra in parrafo.split():
            prueba = f"{actual} {palabra}".strip()
            if c.stringWidth(prueba, fuente, size) <= max_width:
                actual = prueba
            else:
                if actual:
                    lineas.append(actual)
                actual = palabra
        lineas.append(actual)
    while lineas and not lineas[-1]:
        lineas.pop()
    return lineas


def _texto_en_caja(c, x, top, bottom, texto, max_width, size=8, size_min=6):
    """Una o dos líneas centradas verticalmente en una celda alta (puesto,
    lugar y fecha del suceso)."""
    if not texto:
        return
    if c.stringWidth(str(texto), "Helvetica", size) <= max_width:
        _texto(c, x, (top + bottom) / 2 + 2.8, texto, size=size)
        return
    for tam in (7.0, 6.5, size_min):
        lineas = _envolver(c, str(texto), tam, max_width)
        if len(lineas) <= 2:
            break
    lineas = lineas[:2]
    centro = (top + bottom) / 2
    for i, linea in enumerate(lineas):
        _texto(c, x, centro - 1 + i * (tam + 1), linea, size=tam, max_width=max_width)


def _encabezado(c, incidencia):
    c.setFillColor(black)
    _texto(c, 248.5, 139.5, _fecha_str(incidencia.fecha_reporte), size=8.5, max_width=90)
    _texto(c, 248.5, 162.4, incidencia.hora_reporte, size=8.5, max_width=90)
    _texto_en_caja(c, 423.5, 148.0, 170.8, incidencia.lugar_fecha_suceso, max_width=91)

    c.setFillColor(_ROJO_FOLIO)
    _texto(c, 469.2, 140.0, f"No. {incidencia.folio}", size=10, bold=True, center=True, max_width=92, size_min=6.5)

    c.setFillColor(black)
    _texto(c, 190.5, 184.0, incidencia.empleado_id, size=8, max_width=148)
    _texto(c, 190.5, 199.0, incidencia.empleado_nombre, size=8, max_width=148, size_min=6)
    _texto_en_caja(c, 190.5, 203.2, 226.0, incidencia.empleado_puesto, max_width=148)
    _texto(c, 190.5, 236.6, incidencia.empleado_supervisor, size=8, max_width=148, size_min=6)
    _texto(c, 190.5, 251.3, incidencia.empleado_departamento, size=8, max_width=148, size_min=6)

    marcados = {t.strip().upper() for t in (incidencia.tipos_incidente or "").split(",") if t.strip()}
    c.setFont("Helvetica-Bold", 9)
    for tipo, (x, centro) in _CHECKS.items():
        if tipo in marcados:
            c.drawCentredString(x, _y(centro + 3.2), "X")


def _fila_tabla(c, fila_top, item):
    base = fila_top + 9.8
    c.setFillColor(black)
    _texto(c, _COL_CANTIDAD_X, base, _cantidad_str(item.cantidad), size=8, center=True, max_width=36)
    _texto(c, _COL_ECONOMICO_X, base, item.numero_economico, size=7.5, center=True, max_width=60, size_min=6)
    _texto(c, _COL_DESCRIPCION_X, base, item.descripcion, size=7.5, max_width=_COL_DESCRIPCION_ANCHO, size_min=5.5)
    _texto(c, _COL_ESTADO_X, base, item.estado_previo, size=7.5, center=True, max_width=74, size_min=6)
    if item.valor_aprox is not None:
        _texto(c, _COL_VALOR_X, base, f"${item.valor_aprox:,.2f}", size=7.5, center=True, max_width=92, size_min=6)


def _ruta_foto(item):
    if not item.foto_producto:
        return None
    ruta = UPLOAD_ROOT / item.foto_producto
    return ruta if ruta.is_file() else None


# Las fotos de los vales vienen de la cámara de la tablet (4-8 MB, miles de
# pixeles): metidas tal cual el PDF pesaba decenas de MB y tardaba tanto que
# no se alcanzaba a imprimir. Para un cuadro de ~1.5 pulgadas bastan 700 px.
_FOTO_MAX_PX = 700


def _foto_reducida(ruta: Path) -> Path:
    """Copia reducida de la foto, guardada en disco junto a las miniaturas
    (uploads_thumbs/impresion/...): se hace una sola vez por foto, las
    siguientes impresiones ya la encuentran hecha."""
    destino = Path(f"{Path(settings.UPLOAD_DIR)}_thumbs") / "impresion" / ruta.relative_to(UPLOAD_ROOT).with_suffix(".jpg")
    if destino.is_file() and destino.stat().st_mtime >= ruta.stat().st_mtime:
        return destino
    with Image.open(ruta) as im:
        # Un JPEG se puede leer ya reducido (mucho más rápido que leerlo
        # completo y luego achicarlo).
        im.draft("RGB", (_FOTO_MAX_PX * 2, _FOTO_MAX_PX * 2))
        im = ImageOps.exif_transpose(im)  # la foto como se ve en la tablet, no girada
        im = im.convert("RGB")
        im.thumbnail((_FOTO_MAX_PX, _FOTO_MAX_PX))
        destino.parent.mkdir(parents=True, exist_ok=True)
        im.save(destino, "JPEG", quality=82, optimize=True)
    return destino


def _imagen(ruta):
    return ImageReader(str(_foto_reducida(ruta)))


def _foto_en_caja(c, ruta, etiqueta, x0, x1, top, bottom):
    """Tapa el letrero de muestra del cuadro y pone la foto, con el número
    económico abajo para saber de qué herramienta es."""
    # Solo el interior: los bordes del cuadro miden ~0.6 pt de grueso.
    lado, arriba_abajo = 0.8, 1.8
    c.setFillColor(white)
    c.rect(x0 + lado, _y(bottom - arriba_abajo), x1 - x0 - 2 * lado, bottom - top - 2 * arriba_abajo, fill=1, stroke=0)
    alto_etiqueta = 10 if etiqueta else 0
    try:
        c.drawImage(
            _imagen(ruta), x0 + 3, _y(bottom - 3 - alto_etiqueta),
            width=x1 - x0 - 6, height=bottom - top - 6 - alto_etiqueta,
            preserveAspectRatio=True, anchor="c", mask="auto",
        )
    except Exception:
        return
    if etiqueta:
        c.setFillColor(black)
        _texto(c, (x0 + x1) / 2, bottom - 3.5, etiqueta, size=7, center=True, max_width=x1 - x0 - 6, size_min=5.5)


def _fotos(c, items):
    """Fotos de las herramientas de ESTA hoja en el espacio de "Imagen de la
    herramienta reportada". Con 1 o 2 fotos se usan los 2 cuadros del
    formato; con 3 se redibujan 3 cuadros iguales en ese mismo espacio para
    no dejar ninguna fuera."""
    con_foto = [(ruta, item.numero_economico or "") for item in items if (ruta := _ruta_foto(item))]
    if len(con_foto) <= len(_CUADROS_FOTO):
        for (ruta, etiqueta), cuadro in zip(con_foto, _CUADROS_FOTO):
            _foto_en_caja(c, ruta, etiqueta, *cuadro)
        return
    top, bottom = _CUADROS_FOTO[0][2], _CUADROS_FOTO[0][3]
    # Tapa los 2 cuadros de muestra y dibuja 3 del mismo alto, repartidos.
    c.setFillColor(white)
    # Sin tocar la línea de abajo de la tabla ni la de arriba de la descripción.
    c.rect(_ZONA_FOTOS_X0, _y(bottom - 0.8), _ZONA_FOTOS_X1 - _ZONA_FOTOS_X0, bottom - top - 1.6, fill=1, stroke=0)
    c.setStrokeColor(black)
    c.setLineWidth(1.1)
    c.line(_ZONA_FOTOS_X0, _y(top + 0.3), _ZONA_FOTOS_X1, _y(top + 0.3))  # fondo de la tabla
    n = len(con_foto)
    ancho, espacio = 104.0, 22.0
    x = _ZONA_FOTOS_X0 + (_ZONA_FOTOS_X1 - _ZONA_FOTOS_X0 - (n * ancho + (n - 1) * espacio)) / 2
    c.setStrokeColor(black)
    c.setLineWidth(0.6)
    for ruta, etiqueta in con_foto:
        c.rect(x, _y(bottom), ancho, bottom - top, fill=0, stroke=1)
        _foto_en_caja(c, ruta, etiqueta, x, x + ancho, top, bottom)
        x += ancho + espacio


def _descripcion_evento(c, texto, siguiente_hoja):
    """Escribe lo que cabe en los renglones del formato y regresa lo que
    sobró ("" si cupo todo), que sigue en la hoja siguiente — sin repetir lo
    ya escrito."""
    if not texto:
        return ""
    for tam in (8.0, 7.5, 7.0):
        lineas = _envolver(c, texto, tam, _DESC_ANCHO)
        if len(lineas) <= _DESC_RENGLONES:
            break
    resto = ""
    if len(lineas) > _DESC_RENGLONES:
        sobrantes = [l for l in lineas[_DESC_RENGLONES:] if l]
        lineas = lineas[:_DESC_RENGLONES]
        aviso = f" … (continúa en la hoja {siguiente_hoja})"
        palabras, quitadas = lineas[-1].split(), []
        while palabras and c.stringWidth(" ".join(palabras) + aviso, "Helvetica", tam) > _DESC_ANCHO:
            quitadas.insert(0, palabras.pop())
        lineas[-1] = " ".join(palabras) + aviso
        resto = " ".join([" ".join(quitadas)] + sobrantes).strip()
    c.setFillColor(black)
    for i, linea in enumerate(lineas):
        _texto(c, _DESC_X, _DESC_PRIMERA_BASE + _DESC_INTERLINEA * i, linea, size=tam, max_width=_DESC_ANCHO)
    return resto


def _sin_firmas(c):
    """En las hojas que no son la última: se tapan las firmas y la sección
    de resolución (se firman una sola vez, en la última hoja)."""
    c.setFillColor(white)
    c.rect(_ZONA_FIRMAS_X0, _y(_ZONA_FIRMAS_BOTTOM), _ZONA_FIRMAS_X1 - _ZONA_FIRMAS_X0,
           _ZONA_FIRMAS_BOTTOM - _ZONA_FIRMAS_TOP, fill=1, stroke=0)


def _dibujar_hojas(c, incidencia, total):
    """Una hoja del formato por cada 3 herramientas (más las que pida la
    descripción si no cabe). Regresa cuántas hojas salieron."""
    items = list(incidencia.items)
    grupos = [items[i:i + len(_FILAS)] for i in range(0, len(items), len(_FILAS))] or [[]]
    resto = incidencia.descripcion_evento or ""
    hoja = 0
    while hoja < len(grupos) or resto:
        hoja += 1
        grupo = grupos[hoja - 1] if hoja <= len(grupos) else []
        _escalar(c)  # cada hoja nueva empieza sin transformación
        _encabezado(c, incidencia)
        for fila_top, item in zip(_FILAS, grupo):
            _fila_tabla(c, fila_top, item)
        if total is not None:  # la pasada que solo cuenta hojas no carga fotos
            _fotos(c, grupo)
        if hoja > 1 and resto:
            resto = "… " + resto
        resto = _descripcion_evento(c, resto, hoja + 1)
        if total and hoja < total:
            _sin_firmas(c)
        c.showPage()
    return hoja


def _escalar(c):
    """Agranda la hoja para aprovechar el margen de sobra (ver _ESCALA): lo
    escrito encima se dibuja ya escalado, igual que la plantilla escalada,
    así cada hoja se une una sola vez con la plantilla."""
    c.translate(_ESCALA_TX, _ESCALA_TY)
    c.scale(_ESCALA, _ESCALA)


@lru_cache(maxsize=1)
def _plantilla_escalada(_modificada: float) -> bytes:
    """La plantilla ya agrandada, preparada una sola vez (leer sus miles de
    líneas punteadas es lo más lento de todo el PDF)."""
    writer = PdfWriter()
    hoja = writer.add_blank_page(width=_ANCHO_PAGINA, height=_ALTO_PAGINA)
    hoja.merge_transformed_page(
        PdfReader(str(_PLANTILLA)).pages[0], Transformation().scale(_ESCALA, _ESCALA).translate(_ESCALA_TX, _ESCALA_TY),
    )
    salida = BytesIO()
    writer.write(salida)
    return salida.getvalue()


def generar_incidencia_pdf(incidencia) -> bytes:
    # Primera pasada solo para saber cuántas hojas son (las firmas van solo
    # en la última).
    total = _dibujar_hojas(canvas.Canvas(BytesIO(), pagesize=(_ANCHO_PAGINA, _ALTO_PAGINA)), incidencia, None)

    buffer_overlay = BytesIO()
    c = canvas.Canvas(buffer_overlay, pagesize=(_ANCHO_PAGINA, _ALTO_PAGINA))
    _dibujar_hojas(c, incidencia, total)
    c.save()
    buffer_overlay.seek(0)

    overlay = PdfReader(buffer_overlay)
    plantilla = _plantilla_escalada(_PLANTILLA.stat().st_mtime)
    writer = PdfWriter()
    for encima in overlay.pages:
        # Plantilla nueva por hoja: merge_page modifica la página leída.
        pagina = PdfReader(BytesIO(plantilla)).pages[0]
        pagina.merge_page(encima)
        writer.add_page(pagina)

    salida = BytesIO()
    writer.write(salida)
    salida.seek(0)
    return salida.read()
