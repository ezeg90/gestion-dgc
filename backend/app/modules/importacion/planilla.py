"""Planilla modelo e importador de datos iniciales.

Orden de carga: 1 productos, 2 precios, 3 clientes, 4 saldos iniciales.
Cada hoja se puede subir sola (xlsx o csv) o todas juntas en la planilla modelo.
Primero se previsualiza (nada se guarda) y después se confirma.
"""
import csv
import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Dict, List, Optional

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

MAX_DESCOMPRIMIDO = 100 * 1024 * 1024

# (columna, obligatoria, ayuda, ejemplo)
HOJAS: Dict[str, dict] = {
    "productos": {
        "titulo": "Productos",
        "columnas": [
            ("nombre", True, "Nombre del artículo. Si ya existe con ese nombre, se actualiza.", "Salame tipo Milán x kg"),
            ("tipo", False, "producto o servicio (vacío = producto)", "producto"),
            ("unidad", False, "unidad, kg, litro, docena, caja, hora o trabajo (vacío = unidad)", "kg"),
            ("categoria", False, "Se crea si no existe", "Embutidos"),
            ("costo", False, "Costo de referencia, sin signo $", "5200"),
            ("descripcion", False, "Texto libre", ""),
        ],
    },
    "precios": {
        "titulo": "Precios",
        "columnas": [
            ("lista", True, "Nombre de la lista. Se crea si no existe", "Mayorista"),
            ("producto", True, "Nombre exacto del producto (de la hoja Productos)", "Salame tipo Milán x kg"),
            ("precio", True, "Precio de venta, sin signo $", "8900"),
        ],
    },
    "clientes": {
        "titulo": "Clientes",
        "columnas": [
            ("razon_social", True, "Nombre o razón social. Si ya existe (por CUIT o nombre), se actualiza.", "Almacén La Esquina"),
            ("cuit", False, "Con o sin guiones", "20-12345678-9"),
            ("condicion_iva", False, "Responsable inscripto, Monotributo, Consumidor final o Exento", "Monotributo"),
            ("telefono", False, "", "3564 123456"),
            ("email", False, "", ""),
            ("direccion", False, "", "Belgrano 123"),
            ("localidad", False, "", "San Francisco"),
            ("lista_precios", False, "Nombre de la lista que usa (de la hoja Precios)", "Mayorista"),
        ],
    },
    "saldos": {
        "titulo": "Saldos iniciales",
        "columnas": [
            ("cliente", True, "Razón social o CUIT (de la hoja Clientes)", "Almacén La Esquina"),
            ("saldo", True, "Lo que debe hoy. Negativo si tiene saldo a favor", "125000"),
            ("fecha", False, "dd/mm/aaaa (vacío = hoy)", ""),
            ("detalle", False, "Texto libre", "Saldo al pasar al sistema"),
        ],
    },
}
ORDEN = ["productos", "precios", "clientes", "saldos"]

UNIDADES = {"unidad", "kg", "litro", "docena", "caja", "hora", "trabajo"}
SINONIMOS_UNIDAD = {"u": "unidad", "un": "unidad", "unid": "unidad", "unidades": "unidad", "kilo": "kg",
                    "kilos": "kg", "kgs": "kg", "lt": "litro", "lts": "litro", "litros": "litro", "l": "litro",
                    "docenas": "docena", "cajas": "caja", "horas": "hora", "hs": "hora", "trabajos": "trabajo"}
CONDICIONES = {"responsable inscripto": "responsable_inscripto", "ri": "responsable_inscripto",
               "monotributo": "monotributo", "monotributista": "monotributo", "mt": "monotributo",
               "consumidor final": "consumidor_final", "cf": "consumidor_final", "exento": "exento"}


def clave(texto) -> str:
    """Normaliza para comparar: minúsculas, sin acentos ni espacios de más."""
    t = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[\s_]+", " ", t).strip().lower()


def solo_digitos(texto) -> str:
    return re.sub(r"\D", "", str(texto or ""))


def numero(valor) -> Decimal:
    """Acepta 1234,56 · 1.234,56 · 1,234.56 · $ 1234 · números de Excel."""
    if isinstance(valor, (int, float, Decimal)):
        return Decimal(str(valor)).quantize(Decimal("0.01"))
    t = str(valor or "").replace("$", "").replace(" ", "").strip()
    if not t:
        raise ValueError("vacío")
    if "," in t and "." in t:
        t = t.replace(".", "").replace(",", ".") if t.rfind(",") > t.rfind(".") else t.replace(",", "")
    elif "," in t:
        t = t.replace(",", ".")
    elif t.count(".") > 1:
        t = t.replace(".", "")
    try:
        return Decimal(t).quantize(Decimal("0.01"))
    except InvalidOperation:
        raise ValueError(f"'{valor}' no es un número")


def fecha(valor) -> Optional[date]:
    if valor in (None, ""):
        return None
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    t = str(valor).strip()
    for f in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d/%m/%y"):
        try:
            return datetime.strptime(t, f).date()
        except ValueError:
            pass
    raise ValueError(f"'{valor}' no es una fecha (usá dd/mm/aaaa)")


def unidad(valor) -> str:
    u = clave(valor) or "unidad"
    u = SINONIMOS_UNIDAD.get(u, u)
    if u not in UNIDADES:
        raise ValueError(f"unidad '{valor}' no válida (usá {', '.join(sorted(UNIDADES))})")
    return u


def condicion_iva(valor) -> str:
    c = clave(valor)
    if not c:
        return "consumidor_final"
    c = CONDICIONES.get(c, CONDICIONES.get(c.replace("_", " ")))
    if not c:
        raise ValueError(f"condición de IVA '{valor}' no válida")
    return c


@dataclass
class Fila:
    numero: int                 # número de fila en la planilla (encabezado = 1)
    datos: dict
    errores: List[str] = field(default_factory=list)
    accion: str = ""            # crear | actualizar | omitir


def plantilla_xlsx() -> bytes:
    wb = Workbook()
    ayuda = wb.active
    ayuda.title = "Cómo completar"
    azul = PatternFill("solid", fgColor="1E3A8A")
    blanco = Font(bold=True, color="FFFFFF")
    ayuda["A1"] = "Planilla para pasar tus datos al sistema"
    ayuda["A1"].font = Font(bold=True, size=14)
    filas = [
        "Completá las hojas en este orden: 1 Productos, 2 Precios, 3 Clientes, 4 Saldos iniciales.",
        "No cambies los títulos de la fila 1. Las columnas con * son obligatorias; el resto se puede dejar vacío.",
        "La fila 2 de cada hoja es un ejemplo: borrala o reemplazala por tus datos.",
        "Si no tenés alguna hoja (por ejemplo, saldos), dejala vacía.",
        "También podés subir un CSV o un Excel tuyo por hoja, con los mismos títulos de columna.",
        "Al subirla, el sistema te muestra qué va a cargar y qué filas tienen errores, antes de guardar nada.",
    ]
    for i, t in enumerate(filas, start=3):
        ayuda.cell(row=i, column=1, value=f"• {t}")
    ayuda.column_dimensions["A"].width = 110
    for n, tipo in enumerate(ORDEN, start=1):
        h = HOJAS[tipo]
        ws = wb.create_sheet(f"{n} {h['titulo']}")
        for col, (nombre, oblig, nota, ejemplo) in enumerate(h["columnas"], start=1):
            c = ws.cell(row=1, column=col, value=nombre + (" *" if oblig else ""))
            c.fill, c.font = azul, blanco
            ws.cell(row=2, column=col, value=ejemplo or None)
            ws.column_dimensions[c.column_letter].width = max(16, len(ejemplo) + 4, len(nombre) + 6)
            if nota:
                from openpyxl.comments import Comment
                c.comment = Comment(nota, "SGI")
        ws.freeze_panes = "A2"
        if tipo == "productos":
            dv = DataValidation(type="list", formula1='"producto,servicio"', allow_blank=True)
            ws.add_data_validation(dv)
            dv.add("B2:B5000")
            dv2 = DataValidation(type="list", formula1='"unidad,kg,litro,docena,caja,hora,trabajo"', allow_blank=True)
            ws.add_data_validation(dv2)
            dv2.add("C2:C5000")
        if tipo == "clientes":
            dv = DataValidation(type="list", allow_blank=True,
                                formula1='"Consumidor final,Responsable inscripto,Monotributo,Exento"')
            ws.add_data_validation(dv)
            dv.add("C2:C5000")
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _hoja_de(wb, tipo: str):
    """Busca la hoja por nombre ('2 Precios', 'precios'...); si el libro tiene una sola, usa esa."""
    objetivo = clave(HOJAS[tipo]["titulo"])
    for ws in wb.worksheets:
        nombre = re.sub(r"^\d+\s*", "", clave(ws.title))
        if nombre in (objetivo, tipo):
            return ws
    hojas = [ws for ws in wb.worksheets if clave(ws.title) != clave("Cómo completar")]
    return hojas[0] if len(hojas) == 1 else None


def leer_filas(contenido: bytes, nombre_archivo: str, tipo: str) -> List[Fila]:
    """Lee xlsx o csv y devuelve filas con columnas normalizadas. Lanza ValueError si el archivo no sirve."""
    columnas = [c[0] for c in HOJAS[tipo]["columnas"]]
    if nombre_archivo.lower().endswith((".xlsx", ".xlsm")):
        try:
            # Un xlsx es un zip: uno chico puede descomprimirse en gigas y tirar el servidor
            with zipfile.ZipFile(io.BytesIO(contenido)) as z:
                if sum(i.file_size for i in z.infolist()) > MAX_DESCOMPRIMIDO:
                    raise ValueError("El Excel es demasiado grande. Dividilo en varios archivos.")
            wb = load_workbook(io.BytesIO(contenido), data_only=True, read_only=True)
        except ValueError:
            raise
        except Exception:
            raise ValueError("No se pudo abrir el Excel. Guardalo como .xlsx y probá de nuevo.")
        ws = _hoja_de(wb, tipo)
        if ws is None:
            raise ValueError(f"No encontré la hoja '{HOJAS[tipo]['titulo']}' en el Excel.")
        filas = [list(r) for r in ws.iter_rows(values_only=True)]
    elif nombre_archivo.lower().endswith((".csv", ".txt")):
        texto = None
        for enc in ("utf-8-sig", "latin-1"):
            try:
                texto = contenido.decode(enc)
                break
            except UnicodeDecodeError:
                pass
        dialecto = csv.Sniffer().sniff(texto.splitlines()[0] if texto.strip() else ",", delimiters=",;\t")
        filas = list(csv.reader(io.StringIO(texto), dialecto))
    else:
        raise ValueError("Subí un archivo .xlsx o .csv.")

    filas = [(n, f) for n, f in enumerate(filas, start=1) if any(v not in (None, "") for v in f)]
    if not filas:
        return []
    encabezado = [clave(str(v or "").replace("*", "")).replace(" ", "_") for v in filas[0][1]]
    faltan = [c for c, oblig, *_ in HOJAS[tipo]["columnas"] if oblig and c not in encabezado]
    if faltan:
        raise ValueError(f"Faltan las columnas: {', '.join(faltan)}. Usá los títulos de la planilla modelo.")
    ejemplo = {c: e for c, _, _, e in HOJAS[tipo]["columnas"] if e}
    resultado = []
    for n, valores in filas[1:]:
        d = {}
        for col, v in zip(encabezado, valores):
            if col in columnas:
                d[col] = v.strip() if isinstance(v, str) else v
        if all(str(d.get(c) or "") == e for c, e in ejemplo.items()):
            continue  # quedó la fila de ejemplo de la planilla modelo
        resultado.append(Fila(numero=n, datos=d))
    return resultado
