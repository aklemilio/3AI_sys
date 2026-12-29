"""Texto de un PDF, página por página, en un proceso aparte.

Los PDF vienen de internet: uno mal hecho puede bloquear al lector o llenar la memoria. En un
proceso aparte se corta sin afectar al motor. Un PDF escaneado no tiene texto: haría falta OCR.
"""

import json
import subprocess
import sys
import threading

TIEMPO, PAGINAS, CARACTERES = 30, 400, 2_000_000
_TURNO = threading.Semaphore(2)          # leer un PDF gasta procesador: dos a la vez como mucho


def paginas(datos: bytes) -> list[str]:
    """Texto de cada página. ``ValueError`` si no se puede leer."""
    with _TURNO:
        try:
            r = subprocess.run([sys.executable, "-I", "-X", "utf8", __file__], input=datos, capture_output=True, timeout=TIEMPO,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except subprocess.TimeoutExpired:
            raise ValueError("el PDF tarda demasiado en leerse") from None
    if r.returncode:
        raise ValueError("el PDF no se puede leer")
    return json.loads(r.stdout.decode("utf-8"))


def _leer() -> None:
    import io
    import logging

    from pypdf import PdfReader
    logging.disable(logging.CRITICAL)
    salida, total = [], 0
    for pagina in PdfReader(io.BytesIO(sys.stdin.buffer.read())).pages[:PAGINAS]:
        texto = pagina.extract_text() or ""
        salida.append(texto.encode("utf-8", "replace").decode("utf-8"))
        total += len(texto)
        if total > CARACTERES:
            break
    sys.stdout.write(json.dumps(salida, ensure_ascii=False))


if __name__ == "__main__":
    _leer()
