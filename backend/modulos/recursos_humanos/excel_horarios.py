"""
Planilla de horarios de RRHH ("2026 HORARIOS.xlsx")
---------------------------------------------------
Una hoja por área. En cada hoja:
    fila 1:  PERSONAL | FRANJA HORARIA
    fila 2:  APELLIDO Y NOMBRES | LUNES | MARTES | MIERCOLES | JUEVES | VIERNES
    luego:   filas de personas, intercaladas con filas-título de subsector (solo columna A)
             y al final una fila de totales (sin nombre) que se ignora.
Celdas de día: la franja horaria en texto ("9:00 a 16:00", "8 A 15", "DGAI 9 A 16"...).
El día Home/remoto va pintado de amarillo y/o con una "R" en el texto.
Columnas G en adelante: observaciones libres.

También lee el formato nuevo que genera `exportar` (fila 3 con ENTRADA | SALIDA debajo de cada día,
horas en celdas separadas y el día Home marcado solo en amarillo).
El color de la celda del nombre se guarda tal cual (se usa para el Cód Reg).
"""
import colorsys
import io
import re
from datetime import datetime, time
from typing import List, Optional

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .excel_home_office import _color_relleno, _colores_tema, _normalizar
from .franjas import leer_franja

DIAS = ("LUNES", "MARTES", "MIERCOLES", "JUEVES", "VIERNES")
AMARILLO = "FFFF00"
BLANCO = {"FFFFFF", "000000"}


def es_amarillo(hex_rgb: Optional[str]) -> bool:
    if not hex_rgb:
        return False
    r, g, b = (int(hex_rgb[i:i + 2], 16) / 255 for i in (0, 2, 4))
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    return 52 <= h * 360 <= 68 and s >= 0.6 and v >= 0.7  # FFC000 (naranja, ~45°) no cuenta


def _color_significativo(celda, tema) -> Optional[str]:
    """Color de relleno si no es blanco/transparente."""
    c = _color_relleno(celda, tema)
    if not c or c.upper() in BLANCO:
        return None
    r, g, b = (int(c[i:i + 2], 16) for i in (0, 2, 4))
    if min(r, g, b) >= 245:  # casi blanco
        return None
    return c.upper()


def _buscar_encabezado(ws):
    """Fila y columnas de 'APELLIDO Y NOMBRES' y de cada día (en las primeras 10 filas).

    Formato viejo: una columna por día con la franja en texto ("8 a 15 - R").
    Formato nuevo: debajo de cada día, dos columnas ENTRADA | SALIDA; ahí cada día es (entrada, salida)."""
    for fila in ws.iter_rows(min_row=1, max_row=min(ws.max_row, 10)):
        nombres = {_normalizar(c.value): c.column for c in fila if c.value is not None}
        if all(d in nombres for d in DIAS):
            nro = fila[0].row
            col_nombre = next((col for k, col in nombres.items() if "APELLIDO" in k or "NOMBRE" in k), 1)
            # La columna "CÓD REG" que agrega nuestra exportación no es observación
            ignorar = {col for k, col in nombres.items() if k.replace(" ", "").replace(".", "") == "CODREG"}
            cols = [nombres[d] for d in DIAS]
            if (_normalizar(ws.cell(row=nro + 1, column=cols[0]).value) == "ENTRADA"
                    and _normalizar(ws.cell(row=nro + 1, column=cols[0] + 1).value) == "SALIDA"):
                cols = [(c, c + 1) for c in cols]
            return nro, col_nombre, cols, ignorar
    return None, None, None, set()


def _hora_texto(valor) -> Optional[str]:
    """Hora de una celda ENTRADA/SALIDA (time, datetime, fracción de día o texto) como 'HH:MM'."""
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return None
    if isinstance(valor, (time, datetime)):
        return f"{valor.hour:02d}:{valor.minute:02d}"
    if isinstance(valor, (int, float)) and 0 <= valor < 1:
        minutos = round(valor * 24 * 60)
        return f"{minutos // 60:02d}:{minutos % 60:02d}"
    return str(valor).strip()


def _valor_dia(ws, nro, col):
    """Texto de la franja de un día: en el formato nuevo arma 'HH:MM a HH:MM' con ENTRADA y SALIDA
    (si la celda está combinada o solo tiene texto en ENTRADA, ese texto tal cual)."""
    if not isinstance(col, tuple):
        return ws.cell(row=nro, column=col).value
    entrada = _hora_texto(ws.cell(row=nro, column=col[0]).value)
    salida = _hora_texto(ws.cell(row=nro, column=col[1]).value)
    if entrada and salida:
        return f"{entrada} a {salida}"
    return entrada or salida


def leer(contenido: bytes) -> dict:
    """{"personas": [...], "avisos": [str], "hojas": [str]}

    Cada persona: {hoja, fila, nombre, subsector, color, observacion,
                   dias: [ {tipo: HOME|CONVOCADO|SIN_HORARIO, texto, desde, hasta, lugar} ] * 5}"""
    wb = load_workbook(io.BytesIO(contenido), data_only=True)
    tema = _colores_tema(wb)
    personas, avisos, hojas = [], [], []

    for ws in wb.worksheets:
        if _normalizar(ws.title) == "SIN AREA":
            avisos.append("Hoja \"SIN ÁREA\": son las personas que no estaban en la planilla, se saltea.")
            continue
        fila_enc, col_nombre, cols_dias, cols_ignorar = _buscar_encabezado(ws)
        if not fila_enc:
            avisos.append(f"Hoja \"{ws.title}\": no tiene los encabezados LUNES a VIERNES, se saltea.")
            continue
        hojas.append(ws.title)
        doble = isinstance(cols_dias[0], tuple)  # formato ENTRADA | SALIDA
        ultima_col = cols_dias[-1][1] if doble else max(cols_dias)
        subsector = None
        for nro in range(fila_enc + 1, ws.max_row + 1):
            nombre = ws.cell(row=nro, column=col_nombre).value
            nombre = re.sub(r"\s+", " ", str(nombre)).strip() if nombre is not None else ""
            valores = [_valor_dia(ws, nro, c) for c in cols_dias]
            hay_dias = any(v is not None and str(v).strip() for v in valores)

            if not nombre:
                continue  # fila de totales o vacía
            if not hay_dias:
                subsector = nombre  # fila-título de subsector
                continue

            dias, remotos = [], 0
            for i, col in enumerate(cols_dias):
                celda = ws.cell(row=nro, column=col[0] if doble else col)
                franja = leer_franja(valores[i])
                amarillo = es_amarillo(_color_relleno(celda, tema))
                if franja is None:
                    dias.append({"tipo": "SIN_HORARIO", "texto": None, "desde": None, "hasta": None, "lugar": None})
                    continue
                remoto = franja.remoto or amarillo
                # En el formato ENTRADA | SALIDA el Home se marca solo con el amarillo (sin "R")
                if franja.remoto != amarillo and not doble:
                    avisos.append(f"{ws.title}, fila {nro} ({nombre}), {DIAS[i].capitalize()}: "
                                  + ("tiene R pero no está pintado de amarillo" if franja.remoto
                                     else "está en amarillo pero no tiene R") + "; se toma como Home.")
                if not franja.entendida:
                    avisos.append(f"{ws.title}, fila {nro} ({nombre}), {DIAS[i].capitalize()}: "
                                  f"no se entiende el horario \"{franja.texto}\" (se guarda el texto tal cual).")
                remotos += remoto
                dias.append({
                    "tipo": "HOME" if remoto else "CONVOCADO",
                    "texto": (franja.limpio or franja.texto)[:80] if franja.limpio or not franja.remoto else None,
                    "desde": franja.desde, "hasta": franja.hasta,
                    "lugar": (franja.lugar or None) and franja.lugar[:60],
                })
            if remotos > 1:
                avisos.append(f"{ws.title}, fila {nro} ({nombre}): tiene {remotos} días Home.")

            obs = [str(ws.cell(row=nro, column=c).value).strip()
                   for c in range(ultima_col + 1, ws.max_column + 1)
                   if c not in cols_ignorar
                   and ws.cell(row=nro, column=c).value is not None and str(ws.cell(row=nro, column=c).value).strip()]
            personas.append({
                "hoja": ws.title, "fila": nro, "nombre": nombre, "subsector": subsector,
                "color": _color_significativo(ws.cell(row=nro, column=col_nombre), tema),
                "observacion": " | ".join(obs) or None,
                "dias": dias,
            })
    return {"personas": personas, "avisos": avisos, "hojas": hojas}


# ---------------------------------------------------------------------------
# Exportar (formato ENTRADA | SALIDA)
# ---------------------------------------------------------------------------
#   A: APELLIDO Y NOMBRES | B..K: LUNES..VIERNES, cada uno ENTRADA y SALIDA | L: OBSERVACIONES | M: CÓD REG
OSCURO = "1A3644"
COL_OBS = 2 + 2 * len(DIAS)          # L
COL_COD = COL_OBS + 1                # M


def _relleno(hex_rgb: str) -> PatternFill:
    return PatternFill("solid", start_color=hex_rgb, end_color=hex_rgb)


def _celdas_dia(d: dict):
    """(entrada, salida, texto_combinado) para un día. Si la franja se entiende y no trae lugar
    ("ENTE HU 6 a 12"), van las horas en ENTRADA y SALIDA; si no, el texto en las dos celdas combinadas."""
    texto = (d.get("texto") or "").strip()
    if not texto:
        return None, None, ("R" if d["tipo"] == "HOME" else None)
    f = leer_franja(texto)
    if f and f.entendida and not f.lugar:
        return f.desde, f.hasta, None
    return None, None, (f.limpio or f.texto) if f else texto


def exportar(personas: List[dict]) -> bytes:
    """personas: [{area, subsector, apellido, nombre, color, observacion, cod_reg,
                   dias: [{tipo, texto}] * 5}] ya ordenadas."""
    wb = Workbook()
    wb.remove(wb.active)
    fino = Side(style="thin", color="BFBFBF")
    separador = Side(style="medium", color="595959")   # entre días y bloques
    negrita = Font(bold=True)
    encabezado = Font(bold=True, color="FFFFFF")
    centro = Alignment(horizontal="center", vertical="center")

    def borde(col: int) -> Border:
        izq = separador if col in (2, COL_OBS, COL_COD) or (col >= 2 and col < COL_OBS and col % 2 == 0) else fino
        return Border(left=izq, right=fino, top=fino, bottom=fino)

    areas = []
    for p in personas:
        if (p.get("area") or "SIN ÁREA") not in areas:
            areas.append(p.get("area") or "SIN ÁREA")

    for area in areas:
        ws = wb.create_sheet(re.sub(r"[\\/*?:\[\]]", " ", area)[:31])

        # --- Encabezado (3 filas, fondo oscuro) ---
        ws.cell(row=1, column=1, value="PERSONAL")
        ws.cell(row=1, column=2, value="FRANJA HORARIA")
        ws.merge_cells(start_row=1, start_column=2, end_row=1, end_column=COL_OBS - 1)
        ws.cell(row=2, column=1, value="APELLIDO Y NOMBRES")
        for i, dia in enumerate(DIAS):
            col = 2 + 2 * i
            ws.cell(row=2, column=col, value=dia)
            ws.merge_cells(start_row=2, start_column=col, end_row=2, end_column=col + 1)
            ws.cell(row=3, column=col, value="ENTRADA")
            ws.cell(row=3, column=col + 1, value="SALIDA")
        ws.cell(row=2, column=COL_OBS, value="OBSERVACIONES")
        ws.cell(row=2, column=COL_COD, value="CÓD REG")
        for fila in (1, 2, 3):
            for col in range(1, COL_COD + 1):
                celda = ws.cell(row=fila, column=col)
                celda.font = encabezado
                celda.fill = _relleno(OSCURO)
                celda.alignment = centro
                celda.border = borde(col)

        # --- Personas ---
        presentes = [0] * len(DIAS)
        subsector = object()
        for p in (x for x in personas if (x.get("area") or "SIN ÁREA") == area):
            if p.get("subsector") != subsector:
                subsector = p.get("subsector")
                if subsector:
                    ws.append([subsector])
                    ws.cell(row=ws.max_row, column=1).font = negrita
                    ws.cell(row=ws.max_row, column=1).fill = _relleno("B4C6E7")
            fila = ws.max_row + 1
            ws.cell(row=fila, column=1, value=f"{p['apellido']},{p['nombre']}".upper())
            if p.get("color"):
                ws.cell(row=fila, column=1).fill = _relleno(p["color"])
            ws.cell(row=fila, column=COL_OBS, value=p.get("observacion") or None)
            ws.cell(row=fila, column=COL_COD, value=p.get("cod_reg") or None)

            for i, d in enumerate(p["dias"]):
                col = 2 + 2 * i
                entrada, salida, texto = _celdas_dia(d)
                if texto is not None:
                    ws.cell(row=fila, column=col, value=texto)
                    ws.merge_cells(start_row=fila, start_column=col, end_row=fila, end_column=col + 1)
                else:
                    ws.cell(row=fila, column=col, value=entrada)
                    ws.cell(row=fila, column=col + 1, value=salida)
                for c in (col, col + 1):
                    celda = ws.cell(row=fila, column=c)
                    celda.number_format = "hh:mm"
                    celda.alignment = Alignment(horizontal="center" if texto is not None else "right")
                    if d["tipo"] == "HOME":
                        celda.fill = _relleno(AMARILLO)
                if d["tipo"] == "CONVOCADO":
                    presentes[i] += 1
            for col in range(1, COL_COD + 1):
                ws.cell(row=fila, column=col).border = borde(col)

        # Totales sin nombre (así no se confunde con una persona al reimportar), debajo de cada SALIDA
        fila = ws.max_row + 1
        for i, n in enumerate(presentes):
            celda = ws.cell(row=fila, column=3 + 2 * i, value=n)
            celda.font = negrita
            celda.alignment = Alignment(horizontal="right")
        ws.cell(row=fila, column=COL_OBS, value="← presenciales por día")
        for col in range(1, COL_COD + 1):
            ws.cell(row=fila, column=col).border = borde(col)

        ws.column_dimensions["A"].width = 34
        for col in range(2, COL_OBS):
            ws.column_dimensions[get_column_letter(col)].width = 10.5
        ws.column_dimensions[get_column_letter(COL_OBS)].width = 40
        ws.column_dimensions[get_column_letter(COL_COD)].width = 32
        ws.freeze_panes = "B4"

    if not wb.worksheets:
        wb.create_sheet("Horarios").append(["Sin datos"])
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()
