"""Análisis local, limitado y no autoritativo de documentos adjuntos.

No usa Router ni servicios externos. El original permanece en PostgreSQL y
ningún dato extraído se convierte en un registro oficial sin confirmación.
"""
from __future__ import annotations

from io import BytesIO
import re
import unicodedata

MAX_PAGES = 6
MAX_TEXT_PER_PAGE = 6000

_TYPE_PATTERNS = {
    "permiso": (r"\bpermiso\s+(?:de\s+)?(?:obra|apertura|rotura|excavacion)\b",
                r"\bautorizacion\s+(?:de\s+)?(?:obra|apertura|rotura)\b"),
    "memoria_descriptiva": (r"\bmemoria\s+descriptiva\b",),
    "presupuesto": (r"\bcomputo\s+y\s+presupuesto\b",
                    r"\bpresupuesto\s+(?:nro|numero|n)\s*[:.\-º°#]*\s*\d{3,6}\b"),
}
_BUDGET = re.compile(
    r"\b(?:presupuesto|pto)\s*(?:nro|numero|n)?\s*[:.\-º°#]*\s*(\d{3,6})(?!\d)",
    re.I,
)
_PERMIT = re.compile(
    r"\bpermiso\s*(?:nro|numero|n)\s*[:.\-º°#]*\s*([A-Z0-9][A-Z0-9/\-]{2,24})\b",
    re.I,
)
_ADDRESS = re.compile(
    r"\b(?:ubicacion|direccion|domicilio\s+de\s+obra)\s*[:\-]\s*([^\n\r]{6,100})",
    re.I,
)


def _normalized(value: str) -> str:
    value = unicodedata.normalize("NFKD", value)
    return "".join(ch for ch in value if not unicodedata.combining(ch)).lower()


def analyze(data: bytes, kind: str) -> dict:
    """Devuelve evidencia y campos propuestos, nunca una decisión de guardado."""
    result = {"version": 1, "tipo": "sin_clasificar", "metodo": "texto_pdf_local",
              "campos": {}, "paginas_revisadas": 0, "advertencias": []}
    if kind != "pdf":
        result["metodo"] = "imagen_sin_ocr"
        result["advertencias"].append("Imagen pendiente de extracción visual; no se infiere el tipo.")
        return result
    try:
        from pypdf import PdfReader
        reader = PdfReader(BytesIO(data), strict=False)
        if reader.is_encrypted:
            result["advertencias"].append("PDF cifrado: no se extrajo texto.")
            return result
        pages = []
        for index in range(min(len(reader.pages), MAX_PAGES)):
            raw = reader.pages[index].extract_text() or ""
            pages.append((index + 1, _normalized(raw[:MAX_TEXT_PER_PAGE])))
        result["paginas_revisadas"] = len(pages)
        if len(reader.pages) > MAX_PAGES:
            result["advertencias"].append("Solo se revisaron las primeras seis páginas.")
    except Exception:
        # No registrar errores de librerías: pueden incluir fragmentos privados.
        result["advertencias"].append("No se pudo extraer texto de este PDF.")
        return result

    combined = "\n".join(text for _, text in pages)
    if not combined.strip():
        result["advertencias"].append("PDF sin texto seleccionable; requiere OCR.")
        return result
    matched = [kind_name for kind_name, patterns in _TYPE_PATTERNS.items()
               if any(re.search(pattern, combined) for pattern in patterns)]
    if len(matched) == 1:
        result["tipo"] = matched[0]
    elif len(matched) > 1:
        result["tipo"] = "ambiguo"
        result["advertencias"].append("Se encontraron indicios de varios tipos de documento.")

    for field, pattern in (("presupuesto", _BUDGET), ("numero_permiso", _PERMIT),
                           ("direccion", _ADDRESS)):
        occurrences = [(match.group(1).strip(" .;"), number)
                       for number, text in pages for match in pattern.finditer(text)]
        distinct = {value for value, _ in occurrences}
        if len(distinct) == 1:
            value, page = occurrences[0]
            result["campos"][field] = {"valor": value, "pagina": page,
                                        "estado": "propuesto"}
        elif len(distinct) > 1:
            result["advertencias"].append(
                f"Hay valores contradictorios para {field}; no se propuso ninguno.")
    return result
