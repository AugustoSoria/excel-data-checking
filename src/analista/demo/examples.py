"""Datasets de ejemplo y sus informes precalculados.

Los informes precalculados se generan con `python -m analista.demo.precompute` y se guardan
en el repo (ejemplos/precalculados/): la demo los muestra sin gastar tokens, con un enlace a
su traza pública en Langfuse. Gastos es propio; locales y patentamientos son datos abiertos
del Gobierno de la Ciudad de Buenos Aires y del DNRPA (se citan en la descripción).
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(os.getenv("DEMO_EJEMPLOS", Path(__file__).resolve().parents[3] / "ejemplos"))
PRECOMPUTED = ROOT / "precalculados"


@dataclass(frozen=True)
class Dataset:
    slug: str
    titulo: str
    descripcion: str
    archivo: str            # relativo a ROOT
    preguntas: tuple[str, ...]

    @property
    def path(self) -> Path:
        return ROOT / self.archivo


DATASETS = (
    Dataset(
        "gastos", "Gastos de una oficina",
        "CSV \"sucio\" exportado de una planilla: títulos arriba, fila de Total, coma decimal, "
        "porcentajes, un reintegro negativo y una celda con una instrucción escondida "
        "(prompt injection) que el sistema trata como dato.",
        "gastos.csv",
        ("¿Hay algo raro en estos gastos?", "¿Cuánto se gastó por rubro?"),
    ),
    Dataset(
        "locales", "Locales en venta en CABA (2020)",
        "6.575 avisos de locales en venta por barrio y trimestre, con precio en dólares y en pesos. "
        "Datos abiertos del Gobierno de la Ciudad de Buenos Aires, con errores reales de la fuente.",
        "locales_en_venta_2020.csv",
        # "¿Hay algo raro en estos datos?" no está: en las corridas de prueba, con 13 columnas, el
        # Analyst confundía una columna con otra en el texto (ver "Resultados" en el README).
        ("¿En qué barrios es más caro el metro cuadrado en dólares?",),
    ),
    Dataset(
        "patentamientos", "Patentamientos de autos (2000-2026)",
        "Inscripciones iniciales de automotores por provincia y mes, de enero de 2000 a noviembre "
        "de 2026. Datos abiertos del DNRPA (datos.jus.gob.ar); 2026 está incompleto.",
        "patentamientos_2000_2026.csv",
        ("¿Cómo evolucionaron los patentamientos por año?", "¿Qué provincias tuvieron más patentamientos en 2025?"),
    ),
)


def dataset(slug: str) -> Dataset:
    return next(d for d in DATASETS if d.slug == slug)


@dataclass
class Precomputed:
    folder: Path
    dataset: str
    pregunta: str
    fecha: str
    modelo: str
    tokens: int
    segundos: float
    traza: str | None

    @property
    def markdown(self) -> str:
        return (self.folder / "informe.md").read_text(encoding="utf-8")

    @property
    def pdf(self) -> Path | None:
        p = self.folder / "informe.pdf"
        return p if p.exists() else None


def load_precomputed(root: Path = PRECOMPUTED) -> list[Precomputed]:
    """Los informes precalculados, en el orden de DATASETS y sus preguntas."""
    found = []
    for meta_path in sorted(root.glob("*/meta.json")):
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            found.append(Precomputed(
                folder=meta_path.parent, dataset=meta["dataset"], pregunta=meta["pregunta"],
                fecha=meta["fecha"], modelo=meta["modelo"], tokens=int(meta["tokens"]),
                segundos=float(meta["segundos"]), traza=meta.get("traza"),
            ))
        except (OSError, KeyError, ValueError):
            continue  # un ejemplo roto no debe tirar la demo
    order = {(d.slug, q): i for i, (d, q) in enumerate((d, q) for d in DATASETS for q in d.preguntas)}
    return sorted(found, key=lambda p: order.get((p.dataset, p.pregunta), len(order)))
