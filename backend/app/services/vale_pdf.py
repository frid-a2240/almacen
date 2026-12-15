"""Vale electrónico: escribe los datos del movimiento directo sobre el PDF
real de la plantilla (backend/app/templates/vale_equipo_herramienta.pdf),
en vez de recrear el diseño — mismo criterio que inventario_excel.py con la
plantilla .xlsm: la plantilla real no se toca, solo se le escribe encima.

La plantilla se arma en varios pasos, todos hechos una sola vez (no en cada
request):
1. El Excel oficial "vale equipo excel.xlsx" (una sola copia del vale, sin
   duplicar, y con 2 renglones menos de herramienta que el original —de 8 a
   6— para poder agrandar el resto sin que se corte al imprimir) se exporta
   a PDF vía Excel/COM al Zoom que mejor llena una hoja Carta sin deformar
   las casillas de "Buen Estado/Dañado/No Recibido" (que en el Excel
   original no eran cuadradas).
2. El logo (que en el Excel/Word original viene recortado distinto al logo
   real de ISP, mucho más ancho/plano) se tapa y se redibuja encima con el
   archivo oficial, en su proporción real.
3. Ese PDF de una sola copia se "apila" dos veces en una misma hoja con
   pypdf (Transformation().translate + merge_page) — así no depende de que
   alguien duplique filas a mano en el Excel — con una línea punteada entre
   copias (justo al centro de la hoja) para guiar el corte con tijeras.

Coordenadas en puntos PDF (origen abajo-izquierda), calibradas a mano contra
la plantilla en Carta (612x792pt) — DELTA_COPIA_2 es la distancia vertical
entre la copia de arriba y la de abajo: es EXACTA (394.784pt), la misma que
se usó para apilar las dos copias, no una medición aproximada.
"""
from datetime import date
from io import BytesIO
from pathlib import Path

from pypdf import PdfReader, PdfWriter
from reportlab.lib.colors import black, white
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

_PLANTILLA = Path(__file__).resolve().parent.parent / "templates" / "vale_equipo_herramienta.pdf"
_ALTO_PAGINA = 792.0
# La copia 1 no arranca exactamente en el borde de la hoja: se bajó 2pt (y
# la copia 2 394.784pt) para dejar 14pt de margen arriba y abajo — la
# primera versión apilada dejaba solo ~11pt abajo, y se cortaba al imprimir
# en impresoras que no llegan tan cerca del borde del papel. El espacio
# entre copias tiene una línea punteada para guiar el corte con tijeras,
# dibujada directamente en la plantilla (no en cada request), justo al
# centro de la hoja (ambos márgenes son iguales, 14pt).
_DELTA_COPIA_1 = 2.0
_DELTA_COPIA_2 = 394.784

# Tabla de herramientas: 6 renglones, medidos en la plantilla — el primero
# (con datos) al centro de su celda, y cada uno siguiente 17.04pt más abajo
# (la altura real de cada renglón de la tabla).
_FILA_1 = 138.2
_ALTO_FILA = 17.04
_FILAS_POR_HOJA = 6

# Bloque de firmas de cada copia (Autorizado / Nombre y Firma de Entrega /
# Recibido / Observaciones / Renovación), medido en la plantilla: de la línea
# de abajo de la tabla a la línea de arriba de las notas, sin tocar los
# bordes. Si el vale lleva más de 6 herramientas sale una hoja más por cada
# 6, y este bloque se tapa en todas menos la última (se firma una sola vez).
_FIRMAS_X0, _FIRMAS_X1 = 14.0, 593.8
_FIRMAS_TOP, _FIRMAS_BOTTOM = 234.5, 334.6
_FIRMAS_DELTA_COPIA_2 = 392.8

# Mismo tipo de letra que usa la plantilla ("Mont Book") — el .otf original
# tiene contornos PostScript que reportlab no soporta, así que se usa una
# conversión a contornos TrueType (backend/app/assets/fonts), hecha una sola
# vez con otf2ttf; no hay variante negrita disponible, se usa la misma para
# todo el texto.
_FUENTE = "MontBook"
pdfmetrics.registerFont(
    TTFont(_FUENTE, str(Path(__file__).resolve().parent.parent / "assets" / "fonts" / "Mont-Book.ttf"))
)


def _y(top):
    """Convierte "distancia desde arriba" (como se mide a simple vista en la
    plantilla) a la coordenada Y de reportlab (origen abajo)."""
    return _ALTO_PAGINA - top


def _texto(c, x, top, texto, size=8, center=False, max_width=None, size_min=None):
    """Dibuja texto; si no cabe en max_width, primero reduce el tamaño de
    letra (hasta size_min, cuando se da) para no perder ninguna letra —
    solo trunca si ni con la letra más chica permitida cabe."""
    if not texto:
        return
    texto = str(texto)
    if max_width:
        tam = size
        while size_min and tam > size_min and c.stringWidth(texto, _FUENTE, tam) > max_width:
            tam -= 0.2
        size = tam
        while texto and c.stringWidth(texto, _FUENTE, size) > max_width:
            texto = texto[:-1]
    c.setFont(_FUENTE, size)
    if center:
        c.drawCentredString(x, _y(top), texto)
    else:
        c.drawString(x, _y(top), texto)


def _campos_copia(c, m, d):
    fecha = m["fecha_movimiento"]
    fecha_str = fecha.strftime("%d/%m/%Y") if isinstance(fecha, date) else (fecha or "")
    # Hora de fin: hora real de entrega, capturada a mano — se pega junto a
    # la fecha porque es el mismo dato que ya imprimía la plantilla ("Fecha
    # de Entrega"), nada más que ahora completo con la hora si se capturó.
    if m.get("hora_entrega"):
        fecha_str = f"{fecha_str} {m['hora_entrega']}"

    # Fecha de Entrega: la etiqueta va en una sola línea — el valor va
    # debajo, centrado en lo que le queda de celda.
    _texto(c, 411, 41 + d, fecha_str, size=7.5, center=True, max_width=78, size_min=5.5)
    # Folio / No.: celda angosta a la derecha del título, debajo del
    # encabezado "No." en rojo.
    _texto(c, 548.5, 40.8 + d, str(m.get("numero_de_vale") or ""), size=11, center=True)

    # No. de Empleado / Nombre Completo / Puesto: una sola línea cada uno,
    # el valor a la derecha de su etiqueta — el "top" que da pdfplumber para
    # la etiqueta es el borde de arriba de la letra, no la línea base; para
    # alinear el valor con la etiqueta se usa el "bottom" de la etiqueta
    # (borde de abajo, práctimente la línea base) en vez de su "top".
    _texto(c, 79, 60.8 + d, m.get("id_numero_empleado"), size=7, max_width=32, size_min=5.5)
    _texto(c, 186.6, 60.8 + d, m.get("nombre_de_empleado"), size=7.5, max_width=179, size_min=6)
    _texto(c, 399, 60.8 + d, m.get("puesto_posicion"), size=7.5, max_width=188)

    # Proyecto o Área de Trabajo (=Departamento) / Nombre del Supervisor —
    # valor en la misma línea, a la derecha de cada etiqueta (mismo criterio
    # de usar el "bottom" de la etiqueta, no su "top").
    _texto(c, 116.3, 79.8 + d, m.get("departamento"), size=7.5, max_width=118)
    _texto(c, 323.5, 79.8 + d, m.get("jefe_inmediato"), size=7.5, max_width=263)

    # Renglones de herramienta de la tabla — hasta 6 por hoja (lo que quepa
    # en la plantilla; ver generar_vale_pdf para más de 6). _ALTO_FILA es la distancia
    # entre el centro de un renglón y el siguiente, medida directo en la
    # plantilla (17.04pt); las celdas de Cant y N° Económico son angostas,
    # así que necesitan max_width igual que las demás o un valor largo se
    # desborda encima de la Descripción.
    for i, herramienta in enumerate(m.get("herramientas") or []):
        fila_y = _FILA_1 + i * _ALTO_FILA + d
        _texto(c, 31.1, fila_y, herramienta.get("cantidad"), size=8, center=True, max_width=32, size_min=5.5)
        _texto(c, 81, fila_y, herramienta.get("numero_economico"), size=7.5, center=True, max_width=62, size_min=5.5)
        _texto(c, 117.7, fila_y, herramienta.get("descripcion"), size=7.5, max_width=273)

    # Nombre y Firma de Entrega: el recuadro debajo de "Autorizado"/"Nombre y
    # Firma de Entrega:" es UNA sola celda ancha (sin división entre las dos
    # etiquetas) — se centra bajo la palabra "Nombre y Firma de Entrega:"
    # (que va de x=124.2 a x=196.6, centro≈160.4), con el nombre del usuario
    # que tiene la sesión iniciada cuando se hizo el movimiento (quien
    # entrega la herramienta), no con el del empleado que la recibe.
    # "Autorizado" se deja en blanco — ya no se usa.
    _texto(c, 160.4, 269.9 + d, m.get("nombre_usuario_entrega"), size=8, center=True, max_width=110, size_min=6)


def _tapar_firmas(c):
    c.setFillColor(white)
    for delta in (0.0, _FIRMAS_DELTA_COPIA_2):
        c.rect(_FIRMAS_X0, _y(_FIRMAS_BOTTOM + delta), _FIRMAS_X1 - _FIRMAS_X0, _FIRMAS_BOTTOM - _FIRMAS_TOP, fill=1, stroke=0)
    c.setFillColor(black)


def generar_vale_pdf(movimiento: dict) -> bytes:
    """Una hoja (con sus 2 copias) por cada 6 herramientas, mismo folio en
    todas; las firmas solo en la última."""
    herramientas = list(movimiento.get("herramientas") or [])
    grupos = [herramientas[i:i + _FILAS_POR_HOJA] for i in range(0, len(herramientas), _FILAS_POR_HOJA)] or [[]]

    buffer_overlay = BytesIO()
    c = canvas.Canvas(buffer_overlay, pagesize=(612, 792))
    for n, grupo in enumerate(grupos, start=1):
        ultima = n == len(grupos)
        hoja = {**movimiento, "herramientas": grupo}
        if not ultima:
            hoja["nombre_usuario_entrega"] = None
            _tapar_firmas(c)
        c.setFillColor(black)
        _campos_copia(c, hoja, _DELTA_COPIA_1)
        _campos_copia(c, hoja, _DELTA_COPIA_2)
        c.showPage()
    c.save()
    buffer_overlay.seek(0)

    overlay = PdfReader(buffer_overlay)
    writer = PdfWriter()
    for encima in overlay.pages:
        # Plantilla nueva por hoja: merge_page modifica la página leída.
        pagina = PdfReader(str(_PLANTILLA)).pages[0]
        pagina.merge_page(encima)
        writer.add_page(pagina)

    salida = BytesIO()
    writer.write(salida)
    salida.seek(0)
    return salida.read()
