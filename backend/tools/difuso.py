"""Resolución difusa de entidades por nombre ("constructora nrte", "varilla del 3/8").

Devuelve un candidato único solo cuando la coincidencia es clara; si hay
ambigüedad regresa varios candidatos para que el usuario elija, en lugar de
adivinar. Los candidatos siempre llegan ya filtrados por el alcance del
usuario, así que nunca se sugiere un registro ajeno.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Literal

from rapidfuzz import fuzz, process

PALABRAS_VACIAS = {"de", "del", "la", "el", "los", "las", "y", "sa", "cv", "sab", "rl", "s"}
# Giros comerciales: no distinguen a un cliente o proveedor de otro.
GIROS = {
    "constructora", "distribuidora", "ferreteria", "materiales", "aceros", "acero",
    "comercializadora", "grupo", "industrias", "industrial", "servicios", "proveedora",
    "corporativo", "inmobiliaria", "desarrolladora", "compania", "cia",
}  # fmt: skip
UMBRAL_MINIMO = 60
UMBRAL_PALABRA = 75
UMBRAL_UNICO = 88
MARGEN_UNICO = 8


@dataclass(frozen=True)
class Candidato:
    id: int
    nombre: str
    clave: str | None
    puntaje: float


@dataclass(frozen=True)
class Resolucion:
    estado: Literal["unico", "ambiguo", "ninguno"]
    candidatos: list[Candidato]


def normalizar(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = t.replace("s.a. de c.v.", " ").replace("s. de r.l.", " ")
    t = re.sub(r"[^a-z0-9/.\s-]", " ", t)
    palabras = [p.strip(".-") for p in t.split()]
    return " ".join(p for p in palabras if p and p not in PALABRAS_VACIAS)


def resolver(
    texto: str, candidatos: list[tuple[int, str, str | None]], limite: int = 5
) -> Resolucion:
    """`candidatos`: (id, nombre, clave). La clave exacta gana siempre."""
    consulta = texto.strip()
    for i, nombre, clave in candidatos:
        if clave and clave.lower() == consulta.lower():
            return Resolucion("unico", [Candidato(i, nombre, clave, 100.0)])
    objetivo = normalizar(consulta)
    if not objetivo:
        return Resolucion("ninguno", [])
    por_id = {i: (nombre, clave) for i, nombre, clave in candidatos}
    normalizados = {i: normalizar(nombre) for i, nombre, _ in candidatos}
    exactos = [i for i, n in normalizados.items() if n == objetivo]
    if len(exactos) == 1:
        nombre, clave = por_id[exactos[0]]
        return Resolucion("unico", [Candidato(exactos[0], nombre, clave, 100.0)])
    # Si un solo candidato contiene todas las palabras de la consulta, gana.
    palabras = set(objetivo.split())
    completos = [i for i, n in normalizados.items() if palabras <= set(n.split())]
    if len(completos) == 1:
        nombre, clave = por_id[completos[0]]
        return Resolucion("unico", [Candidato(completos[0], nombre, clave, 100.0)])
    encontrados = process.extract(
        objetivo, normalizados, scorer=fuzz.token_set_ratio, limit=None, score_cutoff=UMBRAL_MINIMO
    )
    if not encontrados:
        return Resolucion("ninguno", [])
    lista = [Candidato(i, por_id[i][0], por_id[i][1], round(p, 1)) for _, p, i in encontrados]
    # Coincidir solo en el giro ("Distribuidora ...") no basta: si la consulta
    # trae palabras distintivas, el candidato debe compartir al menos una.
    distintivas = [t for t in objetivo.split() if t not in GIROS]
    if distintivas:
        lista = [
            c
            for c in lista
            if any(
                fuzz.ratio(t, palabra) >= UMBRAL_PALABRA
                for t in distintivas
                for palabra in normalizados[c.id].split()
            )
        ]
        if not lista:
            return Resolucion("ninguno", [])
    # Medidas y calibres ("3/8", "26", "6x6-10/10") deben coincidir exactamente:
    # la similitud de texto no distingue 3/8 de 5/8.
    medidas = {t for t in objetivo.split() if any(ch.isdigit() for ch in t)}
    if medidas:
        con_medida = [c for c in lista if medidas <= set(normalizados[c.id].split())]
        # Con la medida ya exacta basta una ventaja clara sobre el segundo.
        if len(con_medida) == 1 or (
            len(con_medida) > 1 and con_medida[0].puntaje - con_medida[1].puntaje >= MARGEN_UNICO
        ):
            return Resolucion("unico", con_medida[:1])
        if con_medida:
            lista = con_medida
    lista = lista[:limite]
    mejor = lista[0].puntaje
    segundo = lista[1].puntaje if len(lista) > 1 else 0.0
    if mejor >= UMBRAL_UNICO and mejor - segundo >= MARGEN_UNICO:
        return Resolucion("unico", lista[:1])
    return Resolucion("ambiguo", [c for c in lista if c.puntaje >= mejor - 15])
