# -*- coding: utf-8 -*-
"""
layout_3_5.py
Bloco 3→5 da Fase 5:
  (3) Raio proporcional à Área
  (4) Similaridade → Distância → MDS 2D
  (5) Evitar sobreposições (relaxação determinística)

Entrada esperada pela função principal:
  - clusters: List[Dict] com ao menos {"id": str, "count": int}
  - similarity: matriz NxN (listas de listas) com valores em [0..1] e diagonal = 1.0
Saída:
  - mesma lista de clusters enriquecida com "x", "y" (em px) e "r" (px)

Determinístico: não usa aleatoriedade.
Dependências: numpy
"""

from typing import List, Dict, Tuple
import math
import numpy as np

# -------------------------------------------------------
# (3) Raio proporcional à área (área ~ count normalizado)
# -------------------------------------------------------
def make_radius_scale(counts: List[int], min_r: float = 14.0, max_r: float = 42.0):
    """
    Retorna uma função radius(count) que preserva a proporcionalidade pela ÁREA.
    Se todos os counts forem iguais, usa a área média entre min_r e max_r.
    """
    if not counts:
        # evita divisões futuras; retorna função constante (min_r)
        return lambda c: float(min_r)

    cmin, cmax = min(counts), max(counts)
    amin = math.pi * (min_r ** 2)
    amax = math.pi * (max_r ** 2)

    def area_for_count(c: float) -> float:
        if cmax == cmin:
            return (amin + amax) / 2.0
        t = (c - cmin) / (cmax - cmin)
        # clamp suave para fora de faixa
        t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
        return amin + t * (amax - amin)

    def radius(c: float) -> float:
        return math.sqrt(area_for_count(float(c)) / math.pi)

    return radius

# -------------------------------------------------------
# (4) Similaridade → Distância → MDS (clássico) + normalização
# -------------------------------------------------------
def sim_to_dist(sim: List[List[float]]) -> np.ndarray:
    """
    Converte similaridade (0..1) em distância (D = 1 - S), forçando diagonal zero.
    """
    S = np.array(sim, dtype=float)
    S = np.clip(S, 0.0, 1.0)
    np.fill_diagonal(S, 1.0)
    D = 1.0 - S
    np.fill_diagonal(D, 0.0)
    return D


def classical_mds(D: np.ndarray, k: int = 2) -> np.ndarray:
    """
    MDS métrico clássico via autodecomposição da matriz de Gram.
    Retorna matriz Nxk centrada. Valores negativos pequenos de autovalores são truncados.
    """
    n = int(D.shape[0])
    if n == 0:
        return np.zeros((0, k), dtype=float)

    D2 = D ** 2
    I = np.eye(n)
    ones = np.ones((n, n)) / n
    J = I - ones
    B = -0.5 * (J @ D2 @ J)

    # autovalores em ordem crescente
    vals, vecs = np.linalg.eigh(B)
    idx = np.argsort(vals)[::-1][:k]                 # k maiores
    L = np.diag(np.sqrt(np.maximum(vals[idx], 0.0))) # sqrt(lambda+)
    V = vecs[:, idx]
    X = V @ L                                        # coordenadas centradas
    return X


def normalize_coords(coords: np.ndarray, width: int, height: int, padding: int) -> List[Dict[str, float]]:
    """
    Leva coords arbitrárias para [padding, w-padding] x [padding, h-padding].
    Se a variância for ~0 em algum eixo, centraliza.
    """
    if coords.shape[0] == 0:
        return []

    xs = coords[:, 0]
    ys = coords[:, 1] if coords.shape[1] > 1 else np.zeros_like(xs)

    def scale(v: np.ndarray, lo: float, hi: float) -> np.ndarray:
        vmin, vmax = float(v.min()), float(v.max())
        if vmax - vmin < 1e-12:
            return np.full_like(v, (lo + hi) / 2.0)
        return (v - vmin) / (vmax - vmin) * (hi - lo) + lo

    X = scale(xs, padding, width - padding)
    Y = scale(ys, padding, height - padding)
    return [{"x": float(X[i]), "y": float(Y[i])} for i in range(len(X))]

# -------------------------------------------------------
# (5) Evitar sobreposições (relaxação determinística leve)
# -------------------------------------------------------
def resolve_overlaps(
    XY: List[Dict[str, float]],
    R: List[float],
    width: int,
    height: int,
    padding: int = 20,
    max_iter: int = 400,
    step: float = 0.5,
    keep_in_bounds: bool = True
) -> List[Dict[str, float]]:
    """
    Ajusta posições XY para reduzir sobreposições entre círculos de raios R.
    Algoritmo determinístico: empurra pares que colidem ao longo da reta que os liga.
    - max_iter: iterações de relaxação (aumente se ainda houver colisão)
    - step: intensidade do empurrão (0.4–0.8 costuma ir bem)
    - keep_in_bounds: mantém círculos dentro do retângulo visível
    """
    n = len(XY)
    if n == 0:
        return []

    xs = np.array([p["x"] for p in XY], dtype=float)
    ys = np.array([p["y"] for p in XY], dtype=float)
    rs = np.array(R, dtype=float)

    for _ in range(max_iter):
        moved = 0
        for i in range(n):
            xi, yi, ri = xs[i], ys[i], rs[i]
            for j in range(i + 1, n):
                xj, yj, rj = xs[j], ys[j], rs[j]
                dx = xj - xi
                dy = yj - yi
                dist = math.hypot(dx, dy)
                min_dist = ri + rj + 2.0  # 2px de folga
                if dist < 1e-6:
                    # centros quase coincidentes — empurra em direção fixa determinística
                    theta = (i * 0.61 + j * 1.27) % (2 * math.pi)
                    dx = math.cos(theta)
                    dy = math.sin(theta)
                    dist = 1.0
                if dist < min_dist:
                    overlap = (min_dist - dist)
                    ux, uy = dx / dist, dy / dist
                    push = overlap * 0.5 * step
                    xs[i] -= ux * push
                    ys[i] -= uy * push
                    xs[j] += ux * push
                    ys[j] += uy * push
                    moved += 1

        if keep_in_bounds:
            for i in range(n):
                xs[i] = max(padding + rs[i], min(xs[i], width - padding - rs[i]))
                ys[i] = max(padding + rs[i], min(ys[i], height - padding - rs[i]))

        if moved == 0:
            break

    return [{"x": float(xs[i]), "y": float(ys[i])} for i in range(n)]

# -------------------------------------------------------
# Função orquestradora (3→5)
# -------------------------------------------------------
def layout_circles_3_to_5(
    clusters: List[Dict],
    similarity: List[List[float]],
    width: int = 1100,
    height: int = 700,
    padding: int = 80,
    min_r: float = 14.0,
    max_r: float = 42.0,
    relax_iter: int = 350,
    relax_step: float = 0.6
) -> List[Dict]:
    """
    Enriquece cada cluster com x,y,r.
    - clusters: [{"id": "...", "count": int, ...}, ...]
    - similarity: matriz NxN (mesma ordem que 'clusters')
    """
    n = len(clusters)
    if n == 0:
        return []

    # (3) Raio proporcional à área
    counts = [max(0, c.get("count", 0)) for c in clusters]
    rscale = make_radius_scale(counts, min_r=min_r, max_r=max_r)
    radii = [rscale(c) for c in counts]

    # (4) Similaridade → distância → MDS → normalização
    D = sim_to_dist(similarity)
    coords = classical_mds(D, k=2)
    XY = normalize_coords(coords, width, height, padding)

    # (5) Evitar sobreposições
    XY_relaxed = resolve_overlaps(
        XY, radii, width=width, height=height,
        padding=padding, max_iter=relax_iter, step=relax_step, keep_in_bounds=True
    )

    # Monta saída
    out: List[Dict] = []
    for i, c in enumerate(clusters):
        nc = dict(c)
        nc["x"] = XY_relaxed[i]["x"]
        nc["y"] = XY_relaxed[i]["y"]
        nc["r"] = radii[i]
        out.append(nc)
    return out

__all__ = ["layout_circles_3_to_5", "make_radius_scale", "sim_to_dist", "classical_mds", "normalize_coords", "resolve_overlaps"]

# -------------------------------------------------------
# Execução de teste rápida (opcional)
#   python layout_3_5.py
# -------------------------------------------------------
if __name__ == "__main__":
    demo_clusters = [
        {"id": "A", "count": 62},
        {"id": "B", "count": 30},
        {"id": "C", "count": 22},
        {"id": "D", "count": 50},
    ]
    demo_similarity = [
        [1.0, 0.35, 0.55, 0.40],
        [0.35, 1.0, 0.40, 0.25],
        [0.55, 0.40, 1.0, 0.50],
        [0.40, 0.25, 0.50, 1.0],
    ]
    positioned = layout_circles_3_to_5(
        clusters=demo_clusters,
        similarity=demo_similarity,
        width=1100, height=700, padding=80,
        min_r=14, max_r=42, relax_iter=350, relax_step=0.6
    )
    for p in positioned:
        print(p["id"], "-> x=", round(p["x"],1), "y=", round(p["y"],1), "r=", round(p["r"],1))

