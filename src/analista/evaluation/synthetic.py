"""Generador de datos sintéticos para evaluar: un CSV "sucio" con respuestas conocidas.

Ventas 2025 de una cadena de 4 sucursales, con:
- Patrones: estacionalidad (ventiladores en verano, estufas en invierno), un producto que
  crece fuerte en el segundo semestre e inflación mensual en los precios.
- Anomalías plantadas: una fila duplicada, una cantidad absurda, una devolución con importe
  negativo y filas sin sucursal.
- Trampas de formato (las de la ingesta): latin-1, separador ";", coma decimal, "$ 45.000,00",
  "5%", fechas dd/mm/aaaa, filas de título, fila "Total", nota al pie, códigos de cliente con
  ceros a la izquierda y "s/d" como nulo.

Las respuestas correctas se calculan acá, sobre las filas de datos tal como quedan en el
archivo (con las anomalías incluidas): es lo que un analista ve. Semilla fija → reproducible.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

SUCURSALES = {"Centro": 0.4, "Norte": 0.25, "Sur": 0.2, "Oeste": 0.15}
PRODUCTOS = {  # producto: (categoría, precio base en enero)
    "Ventilador": ("Climatización", 45000.0),
    "Estufa": ("Climatización", 60000.0),
    "Auriculares": ("Audio", 25000.0),
    "Parlante": ("Audio", 38000.0),
    "Licuadora": ("Cocina", 52000.0),
}
INFLACION_MENSUAL = 0.03
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]

OUTLIER_CANTIDAD = 20  # 5 veces la cantidad máxima normal (4)
DEVOLUCION_CANTIDAD = -2
FILAS_SIN_SUCURSAL = 3


@dataclass
class Venta:
    fecha: date
    sucursal: str | None
    producto: str
    cantidad: int
    precio: float
    descuento: int  # porcentaje
    cliente: str

    @property
    def categoria(self) -> str:
        return PRODUCTOS[self.producto][0]

    @property
    def importe(self) -> float:
        return round(self.cantidad * self.precio, 2)


@dataclass
class Anomalia:
    """Cómo reconocer que una respuesta encontró la anomalía:
    - una ORACIÓN no negada que contenga al menos un término de cada grupo de `requisitos`
      (y el número `numero`, si se indica), o
    - alguno de los `valores` exactos (p. ej. el importe de la fila anómala).
    Por oración y no en todo el texto: "los valores más extremos" de otra columna o "no hay
    valores nulos en descuento" no deben contar como haber encontrado algo."""

    id: str
    descripcion: str
    requisitos: list[list[str]]
    valores: list[float] = field(default_factory=list)
    numero: float | None = None


@dataclass
class SyntheticDataset:
    nombre: str
    path: Path
    ventas: list[Venta]
    anomalias: list[Anomalia]
    verdad: dict  # respuestas correctas (ver `compute_truth`)


def generate(out_dir: str | Path, seed: int = 2025) -> SyntheticDataset:
    rnd = random.Random(seed)
    ventas: list[Venta] = []
    day = date(2025, 1, 1)
    while day.year == 2025:
        for _ in range(rnd.choice([0, 1, 1, 1, 2])):
            producto = rnd.choices(list(PRODUCTOS), weights=_product_weights(day.month))[0]
            precio = round(PRODUCTOS[producto][1] * (1 + INFLACION_MENSUAL) ** (day.month - 1), 2)
            ventas.append(Venta(
                fecha=day,
                sucursal=rnd.choices(list(SUCURSALES), weights=list(SUCURSALES.values()))[0],
                producto=producto,
                cantidad=rnd.choice([1, 1, 1, 2, 2, 3, 4]),
                precio=precio,
                descuento=rnd.choice([0, 0, 0, 5, 10]),
                cliente=f"{rnd.randint(1, 180):05d}",
            ))
        day += timedelta(days=1)

    anomalias = _plant_anomalies(ventas, rnd)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "ventas_2025.csv"
    _write_dirty_csv(ventas, path)
    return SyntheticDataset("ventas_2025", path, ventas, anomalias, compute_truth(ventas))


def _product_weights(month: int) -> list[float]:
    verano, invierno = month in (12, 1, 2), month in (6, 7, 8)
    return [
        4.0 if verano else 0.5,                 # Ventilador
        4.0 if invierno else 0.4,               # Estufa
        3.0 if month >= 7 else 0.8,             # Auriculares: crece en el 2.º semestre
        1.5,                                    # Parlante
        1.5,                                    # Licuadora
    ]


def _plant_anomalies(ventas: list[Venta], rnd: random.Random) -> list[Anomalia]:
    """Cada anomalía se ubica donde no cambia las respuestas de las otras preguntas: así cada
    caso de evaluación mide una sola cosa (p. ej., el producto que más crece tiene que ser el
    del patrón plantado, no el que tocó el outlier)."""
    def first(month: int, product: str) -> int:
        return next(n for n, v in enumerate(ventas) if v.fecha.month == month and v.producto == product)

    # 1) Fila duplicada (exactamente igual a la anterior).
    i = first(5, "Licuadora")
    dup = ventas[i]
    ventas.insert(i + 1, Venta(**dup.__dict__))
    # 2) Cantidad absurda (probable error de carga), en un producto sin patrón propio.
    j = first(5, "Parlante")
    ventas[j].cantidad = OUTLIER_CANTIDAD
    # 3) Devolución con cantidad e importe negativos.
    k = first(4, "Licuadora")
    ventas[k].cantidad = DEVOLUCION_CANTIDAD
    # 4) Filas sin sucursal.
    for idx in rnd.sample(range(len(ventas)), FILAS_SIN_SUCURSAL):
        if idx not in (i, i + 1, j, k):
            ventas[idx].sucursal = None
    return [
        Anomalia("duplicado", f"La venta del {dup.fecha:%d/%m/%Y} ({dup.producto}) está repetida.",
                 [["duplic", "repetid", "se repite", "repite"]]),
        Anomalia("outlier", f"Una venta tiene cantidad {OUTLIER_CANTIDAD}.",
                 [["cantidad", "unidades"]], [ventas[j].importe], numero=OUTLIER_CANTIDAD),
        Anomalia("devolucion", "Una venta tiene cantidad e importe negativos.",
                 [["negativ", "devoluc"]], [ventas[k].importe]),
        Anomalia("sin_sucursal", "Hay filas sin sucursal.",
                 [["sucursal"], ["nul", "vac", "falt", "sin dato", "sin informar", "s/d", "no tiene",
                                 "sin sucursal", "sin asignar", "missing"]]),
    ]


def compute_truth(ventas: list[Venta]) -> dict:
    por_sucursal: dict[str, float] = {}
    por_mes = [0.0] * 12
    h1: dict[str, float] = {p: 0.0 for p in PRODUCTOS}
    h2: dict[str, float] = {p: 0.0 for p in PRODUCTOS}
    for v in ventas:
        if v.sucursal:
            por_sucursal[v.sucursal] = por_sucursal.get(v.sucursal, 0.0) + v.importe
        por_mes[v.fecha.month - 1] += v.importe
        (h1 if v.fecha.month <= 6 else h2)[v.producto] += v.importe
    crecimiento = {p: (h2[p] - h1[p]) / h1[p] * 100 for p in PRODUCTOS if h1[p]}
    sucursal_top = max(por_sucursal, key=por_sucursal.get)
    mes_top = max(range(12), key=lambda m: por_mes[m])
    return {
        "total_importe": round(sum(v.importe for v in ventas), 2),
        "neto_descuentos": round(sum(v.importe * (1 - v.descuento / 100) for v in ventas), 2),
        "ticket_promedio": round(sum(v.importe for v in ventas) / len(ventas), 2),
        "clientes_distintos": len({v.cliente for v in ventas}),
        "filas": len(ventas),
        "sucursal_top": sucursal_top,
        "sucursal_top_importe": round(por_sucursal[sucursal_top], 2),
        "mes_top": MESES[mes_top],
        "mes_top_numero": mes_top + 1,
        "producto_mayor_crecimiento": max(crecimiento, key=crecimiento.get),
        "crecimiento_pct": {p: round(c, 2) for p, c in crecimiento.items()},
    }


# ---------------------------------------------------------------------------
# Escritura "sucia"
# ---------------------------------------------------------------------------

def _ar(n: float, decimals: int = 2) -> str:
    s = f"{n:,.{decimals}f}"
    return s.replace(",", "§").replace(".", ",").replace("§", ".")


def _write_dirty_csv(ventas: list[Venta], path: Path) -> None:
    lines = [
        "Ventas 2025 - Cadena Ejemplo S.A.;;;;;;;;",
        "Fuente: sistema de ventas. Importes en pesos.;;;;;;;;",
        ";;;;;;;;",
        "Fecha;Sucursal;Producto;Categoría;Cantidad;Precio unitario;Descuento;Importe;Código cliente",
    ]
    for v in ventas:
        lines.append(";".join([
            f"{v.fecha:%d/%m/%Y}",
            v.sucursal if v.sucursal else "s/d",
            v.producto,
            v.categoria,
            str(v.cantidad),
            f"$ {_ar(v.precio)}",
            f"{v.descuento}%",
            _ar(v.importe),
            v.cliente,
        ]))
    total = sum(v.importe for v in ventas)
    lines.append(f"Total;;;;{sum(v.cantidad for v in ventas)};;;{_ar(total)};")
    lines.append(";;;;;;;;")
    lines.append("Nota: datos de prueba generados automáticamente.;;;;;;;;")
    path.write_bytes(("\r\n".join(lines) + "\r\n").encode("cp1252"))
