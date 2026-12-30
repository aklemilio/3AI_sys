"""Carga los papeles de ``skills/<papel>/SKILL.md`` y compone la ficha (prompt).

El cuerpo del SKILL.md se usa tal cual (en inglés). Las entradas del motor se
añaden al final en una sección «Case inputs», cada una con su nombre; así no
hace falta sustituir marcadores dentro del texto y el SKILL.md sigue siendo
la única definición del papel.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from tresia import SKILLS

PAPELES = ["explorer", "screener", "builder", "attacker", "expert-review", "cross-verdict", "verifier", "researcher", "specialist-review", "interviewer", "clarity-check",
           "researcher-general", "specialist-review-general", "final-proposals", "synthesis", "source-reader"]
ESQUEMA_POR_PAPEL = {
    "explorer": "explorer",
    "screener": "screener",
    "builder": "builder",
    "attacker": "attacker",
    "expert-review": "expert-review",
    "cross-verdict": "cross-verdict",
    "specialist-review": "specialist-review",
    "specialist-review-general": "specialist-review",
    "interviewer": "interviewer-turn",
    "clarity-check": "clarity-check",
    "final-proposals": "final-proposals",
    "synthesis": "synthesis",
    "source-reader": "source-reader",
}
ESQUEMA_POR_TAREA_VERIFICADOR = {
    "merge": "verifier-merge",
    "claims": "verifier-claims",
    "timeline": "verifier-timeline",
    "timeline-table": "verifier-timeline-table",
    "arbitrate": "verifier-arbitrate",
    "framing": "verifier-framing",
    "review": "verifier-review",
    "plain-version": "verifier-plain-version",
    "coverage-check": "verifier-coverage-check",
    "material-summary": "verifier-material-summary",
    "group-reviews": "verifier-group-reviews",
    "personal-data": "verifier-personal-data",
    "source-check": "verifier-source-check",
    "group-findings": "verifier-group-findings",
}

_FRONTMATTER = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.DOTALL)


@dataclass
class Papel:
    nombre: str
    descripcion: str
    cuerpo: str


def cargar(nombre: str) -> Papel:
    texto = (SKILLS / nombre / "SKILL.md").read_text(encoding="utf-8")
    meta, cuerpo = {}, texto
    if m := _FRONTMATTER.match(texto):
        for linea in m.group(1).splitlines():
            if ":" in linea:
                k, v = linea.split(":", 1)
                meta[k.strip()] = v.strip()
        cuerpo = texto[m.end():]
    return Papel(nombre=meta.get("name", nombre), descripcion=meta.get("description", ""), cuerpo=cuerpo.strip())


ESQUEMA_POR_TAREA_INVESTIGADOR = {"panel": "researcher-panel", "round": "researcher-round"}


def esquema_de(papel: str, tarea: str | None = None) -> str | None:
    if papel in ("researcher", "researcher-general"):
        return ESQUEMA_POR_TAREA_INVESTIGADOR.get(tarea or "")
    if papel == "verifier":
        return ESQUEMA_POR_TAREA_VERIFICADOR.get(tarea or "")
    return ESQUEMA_POR_PAPEL.get(papel)


def _formatear(valor) -> str:
    if isinstance(valor, str):
        return valor.strip()
    return "```json\n" + json.dumps(valor, ensure_ascii=False, indent=1) + "\n```"


def solo_tarea(cuerpo: str, tarea: str) -> str:
    """Del SKILL del verificador, la introducción, la tarea pedida y las reglas: las
    demás tareas gastan contexto (8192 tokens en el servidor) sin servir de nada."""
    tareas = re.search(r"^## Tasks.*$", cuerpo, re.MULTILINE)
    reglas = re.search(r"^## Rules", cuerpo, re.MULTILINE)
    if not tareas or not reglas:
        return cuerpo
    bloques = re.split(r"(?m)^(?=### )", cuerpo[tareas.end():reglas.start()])
    elegido = next((x for x in bloques if x.startswith(f"### {tarea}\n")), None)
    if elegido is None:
        return cuerpo
    return f"{cuerpo[:tareas.end()]}\n\n{elegido.strip()}\n\n{cuerpo[reglas.start():]}"


def componer_ficha(papel: str, entradas: dict, tarea: str | None = None) -> str:
    """Prompt completo: papel + tarea (si es del verificador) + entradas del caso."""
    p = cargar(papel)
    partes = [solo_tarea(p.cuerpo, tarea) if tarea else p.cuerpo]
    if tarea:
        partes.append(f"## Task for this call\nRun ONLY the task «{tarea}» described above.")
    if entradas:
        bloques = [f"### {k}\n{_formatear(v)}" for k, v in entradas.items()]
        partes.append("## Case inputs\n\n" + "\n\n".join(bloques))
    partes.append("Answer with a single JSON object inside ONE ```json code block, as specified above.")
    return "\n\n".join(partes) + "\n"
