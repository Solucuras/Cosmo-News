# -*- coding: utf-8 -*-
# Fase 5 pt1 — Blocos 1–2 (keywords) + Blocos 3–5 (raio/posições/anti-sobreposição)
# Autossuficiente: NÃO depende de layout_3_5.py.
import os
import re
import json
import math
import sqlite3
import logging
import unicodedata
from collections import Counter
from math import log
from typing import List, Tuple, Dict, Iterable

# ========= TENTE USAR NUMPY (para MDS). Se não houver, cai em layout em grade (sem erro) =========
try:
    import numpy as np
    HAS_NUMPY = True
except Exception:
    HAS_NUMPY = False

# =========================
# CONFIGURAÇÕES
# =========================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "planilhas.db")
TABLE_NAME = "planilha_dados"
CLUSTER_COL = "cluster_final"
TEXT_COL = "paragrafos"          # <- conforme seu pedido
KEYWORD_COL = "keywordCandidate"

# Colunas para armazenar o resultado do bloco 3–5
VIZ_X_COL = "viz_x"
VIZ_Y_COL = "viz_y"
VIZ_R_COL = "viz_r"

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

# =========================
# STOPWORDS (linhas com "...")
# =========================
RAW_STOPWORDS_LINES = """
"a", "acerca", "adeus", "agora", "ainda", "alem", "algmas", "algo", "algumas", "alguns"
"ali", "além", "ambas", "ambos", "ano", "anos", "antes", "ao", "aonde", "aos"
"apenas", "apoio", "apontar", "apos", "após", "aquela", "aquelas", "aquele", "aqueles", "aqui"
"aquilo", "as", "assim", "através", "atrás", "até", "aí", "baixo", "bastante", "bem"
"boa", "boas", "bom", "bons", "breve", "cada", "caminho", "catorze", "cedo", "cento"
"certamente", "certeza", "cima", "cinco", "coisa", "com", "como", "comprido", "conhecido", "conselho"
"contra", "contudo", "corrente", "cuja", "cujas", "cujo", "cujos", "custa", "cá", "da"
"daquela", "daquelas", "daquele", "daqueles", "dar", "das", "de", "debaixo", "dela", "delas"
"dele", "deles", "demais", "dentro", "depois", "desde", "desligado", "dessa", "dessas", "desse"
"desses", "desta", "destas", "deste", "destes", "deve", "devem", "deverá", "dez", "dezanove"
"dezasseis", "dezassete", "dezoito", "dia", "diante", "direita", "dispoe", "dispoem", "diversa", "diversas"
"diversos", "diz", "dizem", "dizer", "do", "dois", "dos", "doze", "duas", "durante"
"dá", "dão", "dúvida", "e", "ela", "elas", "ele", "eles", "em", "embora"
"enquanto", "entao", "entre", "então", "era", "eram", "essa", "essas", "esse", "esses"
"esta", "estado", "estamos", "estar", "estará", "estas", "estava", "estavam", "este", "esteja"
"estejam", "estejamos", "estes", "esteve", "estive", "estivemos", "estiver", "estivera", "estiveram", "estiverem"
"estivermos", "estivesse", "estivessem", "estiveste", "estivestes", "estivéramos", "estivéssemos", "estou", "está", "estás"
"estávamos", "estão", "eu", "exemplo", "falta", "fará", "favor", "faz", "fazeis", "fazem"
"fazemos", "fazer", "fazes", "fazia", "faço", "fez", "fim", "final", "foi", "fomos"
"for", "fora", "foram", "forem", "forma", "formos", "fosse", "fossem", "foste", "fostes"
"fui", "fôramos", "fôssemos", "geral", "grande", "grandes", "grupo", "ha", "haja", "hajam"
"hajamos", "havemos", "havia", "hei", "hoje", "hora", "horas", "houve", "houvemos", "houver"
"houvera", "houveram", "houverei", "houverem", "houveremos", "houveria", "houveriam", "houvermos", "houverá", "houverão"
"houveríamos", "houvesse", "houvessem", "houvéramos", "houvéssemos", "há", "hão", "iniciar", "inicio", "ir"
"irá", "isso", "ista", "iste", "isto", "já", "lado", "lhe", "lhes", "ligado"
"local", "logo", "longe", "lugar", "lá", "maior", "maioria", "maiorias", "mais", "mal"
"mas", "me", "mediante", "meio", "menor", "menos", "meses", "mesma", "mesmas", "mesmo"
"mesmos", "meu", "meus", "mil", "minha", "minhas", "momento", "muito", "muitos", "máximo"
"mês", "na", "nada", "nao", "naquela", "naquelas", "naquele", "naqueles", "nas", "nem"
"nenhuma", "nessa", "nessas", "nesse", "nesses", "nesta", "nestas", "neste", "nestes", "no"
"noite", "nome", "nos", "nossa", "nossas", "nosso", "nossos", "nova", "novas", "nove"
"novo", "novos", "num", "numa", "numas", "nunca", "nuns", "não", "nível", "nós"
"número", "o", "obra", "obrigada", "obrigado", "oitava", "oitavo", "oito", "onde", "ontem"
"onze", "os", "ou", "outra", "outras", "outro", "outros", "para", "parece", "parte"
"partir", "paucas", "pegar", "pela", "pelas", "pelo", "pelos", "perante", "perto", "pessoas"
"pode", "podem", "poder", "poderá", "podia", "pois", "ponto", "pontos", "por", "porque"
"porquê", "portanto", "posição", "possivelmente", "posso", "possível", "pouca", "pouco", "poucos", "povo"
"primeira", "primeiras", "primeiro", "primeiros", "promeiro", "propios", "proprio", "própria", "próprias", "próprio"
"próprios", "próxima", "próximas", "próximo", "próximos", "puderam", "pôde", "põe", "põem", "quais"
"qual", "qualquer", "quando", "quanto", "quarta", "quarto", "quatro", "que", "quem", "quer"
"quereis", "querem", "queremas", "queres", "quero", "questão", "quieto", "quinta", "quinto", "quinze"
"quáis", "quê", "relação", "sabe", "sabem", "saber", "se", "segunda", "segundo", "sei"
"seis", "seja", "sejam", "sejamos", "sem", "sempre", "sendo", "ser", "serei", "seremos"
"seria", "seriam", "será", "serão", "seríamos", "sete", "seu", "seus", "sexta", "sexto"
"sim", "sistema", "sob", "sobre", "sois", "somente", "somos", "sou", "sua", "suas"
"são", "sétima", "sétimo", "só", "tal", "talvez", "tambem", "também", "tanta", "tantas"
"tanto", "tarde", "te", "tem", "temos", "tempo", "tendes", "tenha", "tenham", "tenhamos"
"tenho", "tens", "tentar", "tentaram", "tente", "tentei", "ter", "terceira", "terceiro", "terei"
"teremos", "teria", "teriam", "terá", "terão", "teríamos", "teu", "teus", "teve", "tinha"
"tinham", "tipo", "tive", "tivemos", "tiver", "tivera", "tiveram", "tiverem", "tivermos", "tivesse"
"tivessem", "tiveste", "tivestes", "tivéramos", "tivéssemos", "toda", "todas", "todo", "todos", "trabalhar"
"trabalho", "treze", "três", "tu", "tua", "tuas", "tudo", "tão", "tém", "têm"
"tínhamos", "um", "uma", "umas", "uns", "usa", "usar", "vai", "vais", "valor"
"veja", "vem", "vens", "ver", "verdade", "verdadeiro", "vez", "vezes", "viagem", "vindo"
"vinte", "você", "vocês", "vos", "vossa", "vossas", "vosso", "vossos", "vários", "vão"
"vêm", "vós", "zero", "à", "às", "área", "é", "éramos",  "és", "último""the", "and", "to", "of", "in", "for", "on", "at", "with",
"by", "from", "as", "it", "this", "that", "these", "those",
"be", "is", "are", "was", "were", "been", "being",
"do", "does", "did", "done",
"have", "has", "had",
"will", "would", "shall", "should", "can", "could", "may", "might", "must",
"not", "no", "nor",
"we", "you", "they", "he", "she", "i", "me", "him", "her", "them", "us", "our", "your", "their"
"""

# ---------- utilidades ----------
def strip_accents(s: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFD", s) if unicodedata.category(ch) != "Mn")

def normalize_token(token: str) -> str:
    t = strip_accents(token.lower())
    t = re.sub(r"[^a-z0-9\-áéíóúâêîôûãõç]", "", t)
    return t

def parse_stopwords_lines(raw_lines: str) -> Iterable[str]:
    for m in re.finditer(r"\"([^\"]+)\"", raw_lines):
        yield m.group(1)

# ---------- SQL/Schema ----------
def ensure_column_exists(conn: sqlite3.Connection, table: str, column: str, coltype: str = "TEXT"):
    cur = conn.cursor()
    cur.execute(f"PRAGMA table_info({table})")
    cols = [row[1] for row in cur.fetchall()]
    if column not in cols:
        logging.info(f"Criando coluna {column} em {table} ...")
        cur.execute(f"ALTER TABLE {table} ADD COLUMN {column} {coltype}")
        conn.commit()
    else:
        logging.info(f"Coluna {column} já existe em {table}.")

def ensure_required_columns(conn: sqlite3.Connection):
    cur = conn.cursor()
    cur.execute(f"PRAGMA table_info({TABLE_NAME})")
    cols = {row[1] for row in cur.fetchall()}
    if CLUSTER_COL not in cols:
        raise ValueError(f"A coluna de cluster '{CLUSTER_COL}' não existe em {TABLE_NAME}.")
    if TEXT_COL not in cols:
        raise ValueError(f"A coluna de texto '{TEXT_COL}' não existe em {TABLE_NAME}.")

def clear_keyword_column(conn, run_id):
    logging.info(f"Limpando valores antigos em {TABLE_NAME}.{KEYWORD_COL} para run_id={run_id} ...")
    cur = conn.cursor()
    cur.execute(f"UPDATE {TABLE_NAME} SET {KEYWORD_COL} = NULL WHERE run_id = ?", (run_id,))
    conn.commit()

def ensure_viz_columns(conn, run_id):
    ensure_column_exists(conn, TABLE_NAME, VIZ_X_COL, "REAL")
    ensure_column_exists(conn, TABLE_NAME, VIZ_Y_COL, "REAL")
    ensure_column_exists(conn, TABLE_NAME, VIZ_R_COL, "REAL")
    cur = conn.cursor()
    logging.info(f"Limpando colunas de visualização ({VIZ_X_COL}, {VIZ_Y_COL}, {VIZ_R_COL}) para run_id={run_id} ...")
    cur.execute(f"UPDATE {TABLE_NAME} SET {VIZ_X_COL}=NULL, {VIZ_Y_COL}=NULL, {VIZ_R_COL}=NULL WHERE run_id = ?", (run_id,))
    conn.commit()

def get_ultimo_run_id(conn):
    cur = conn.cursor()
    cur.execute(f"""
        SELECT run_id
        FROM {TABLE_NAME}
        WHERE {CLUSTER_COL} IS NOT NULL
        GROUP BY run_id
        ORDER BY run_id DESC
        LIMIT 1
    """)
    row = cur.fetchone()
    if not row:
        raise RuntimeError(f"Nenhum run_id encontrado em {TABLE_NAME}.")
    return row[0]


# ---------- NLP ----------
def tokenize(text: str, stopwords_set: set) -> List[str]:
    if not text:
        return []
    raw = re.split(r"[^A-Za-zÀ-ÖØ-öø-ÿ0-9\-]+", text)
    toks = []
    for tok in raw:
        n = normalize_token(tok)
        if not n:
            continue
        if len(n) < 3:
            continue
        if n in stopwords_set:
            continue
        if re.match(r"^\d+$", n):
            continue
        # não permitir termos com letras + dígitos misturados (ex.: '87f11502', 'acao0')
        if re.search(r"[a-zA-Z].*\d|\d.*[a-zA-Z]", n):
            continue
        toks.append(n)
    return toks

# ---------- TF-IDF por cluster (para keywords) ----------
def compute_cluster_keywords(conn, stopwords_set: set, run_id, top_k: int = 12) -> Dict[str, List[Tuple[str, float]]]:
    """
    Calcula os termos mais relevantes (TF-IDF) para cada cluster do último run_id.
    Retorna um dicionário: {cluster_id: [(termo, score), ...]}
    """
    cur = conn.cursor()
    cur.execute(f"SELECT DISTINCT {CLUSTER_COL} FROM {TABLE_NAME} WHERE {CLUSTER_COL} IS NOT NULL AND run_id = ?", (run_id,))
    cluster_ids = [row[0] for row in cur.fetchall()]
    if not cluster_ids:
        raise ValueError("Nenhum cluster encontrado.")

    # Tokeniza os textos de cada cluster
    cluster_docs_tokens: Dict[str, List[List[str]]] = {}
    for cid in cluster_ids:
        cur.execute(f"SELECT {TEXT_COL} FROM {TABLE_NAME} WHERE {CLUSTER_COL} = ? AND {TEXT_COL} IS NOT NULL AND run_id = ?", (cid, run_id))
        texts = [r[0] for r in cur.fetchall()]
        docs = [tokenize(t, stopwords_set) for t in texts]
        docs = [d for d in docs if d]
        cluster_docs_tokens[cid] = docs

    # 1. Conta termos em cada cluster
    tf_by_cluster = {cid: Counter([tok for doc in docs for tok in doc]) for cid, docs in cluster_docs_tokens.items()}
    # 2. Conta em quantos clusters cada termo aparece
    df_counter = Counter()
    for cid, tf in tf_by_cluster.items():
        for term in tf:
            df_counter[term] += 1
    n_clusters = len(cluster_ids)
    # 3. Calcula TF-IDF e pega os top_k
    ranked: Dict[str, List[Tuple[str, float]]] = {}
    for cid in cluster_ids:
        tf = tf_by_cluster[cid]
        tfidf = {}
        for term, freq in tf.items():
            df = df_counter[term]
            idf = log((n_clusters + 1) / (df + 1)) + 1
            tfidf[term] = freq * idf
        ranked[cid] = sorted(tfidf.items(), key=lambda x: -x[1])[:top_k]
    return ranked

def choose_unique_keyword(ranked_terms_by_cluster: Dict[str, List[Tuple[str, float]]], stopwords_set: set) -> Dict[str, str]:
    used = set()
    chosen: Dict[str, str] = {}
    for cid, cand_list in ranked_terms_by_cluster.items():
        kw = None
        for term, _ in cand_list:
            if term in stopwords_set:
                continue
            if term in used:
                continue
            if len(term) < 3:
                continue
            if re.search(r"https?://|www\\.|[_<>{}=@#%]", term):
                continue
            kw = term
            break
        if not kw:
            kw = str(cid)
        chosen[cid] = kw
        used.add(kw)
    return chosen

def write_keywords_to_db(conn: sqlite3.Connection, chosen_by_cluster: Dict[str, str], run_id):
    cur = conn.cursor()
    for cid, kw in chosen_by_cluster.items():
        cur.execute(f"UPDATE {TABLE_NAME} SET {KEYWORD_COL} = ? WHERE {CLUSTER_COL} = ? AND run_id = ?", (kw, cid, run_id))
    conn.commit()
    logging.info(f"Keywords gravadas em {TABLE_NAME}.{KEYWORD_COL} para {len(chosen_by_cluster)} clusters.")

# ---------- Bloco 3–5: clusters base + similaridade TF-IDF ----------
def get_clusters_base(conn, run_id) -> List[Dict]:
    cur = conn.cursor()
    cur.execute(f"""
        SELECT {CLUSTER_COL} AS cid,
               COUNT(*)       AS n,
               MIN({KEYWORD_COL}) AS kw
        FROM {TABLE_NAME}
        WHERE {CLUSTER_COL} IS NOT NULL AND run_id = ?
        GROUP BY {CLUSTER_COL}
        ORDER BY {CLUSTER_COL}
    """, (run_id,))
    clusters = []
    for cid, n, kw in cur.fetchall():
        cid_str = str(cid)
        clusters.append({
            "id": cid_str,
            "name": f"Cluster {cid_str}",
            "count": int(n),
            "keyword": kw if kw else cid_str,
        })
    return clusters

def _cosine_similarity_sparse(vecA: Dict[str, float], vecB: Dict[str, float]) -> float:
    common = set(vecA.keys()) & set(vecB.keys())
    dot = sum(vecA[t] * vecB[t] for t in common)
    na = math.sqrt(sum(v*v for v in vecA.values())) or 1e-9
    nb = math.sqrt(sum(v*v for v in vecB.values())) or 1e-9
    return float(dot / (na * nb))

def build_cluster_tfidf_vectors(conn: sqlite3.Connection, stopwords_set: set, run_id) -> Tuple[List[str], Dict[str, Dict[str, float]]]:
    cur = conn.cursor()
    cur.execute(f"""
        SELECT DISTINCT {CLUSTER_COL}
        FROM {TABLE_NAME}
        WHERE {CLUSTER_COL} IS NOT NULL AND run_id = ?
        ORDER BY {CLUSTER_COL}
    """, (run_id,))
    cluster_ids = [str(r[0]) for r in cur.fetchall()]
    if not cluster_ids:
        raise ValueError(f"Nenhum cluster encontrado para run_id={run_id}")

    # Tokeniza os textos de cada cluster (somente do run_id atual)
    docs_by_cluster: Dict[str, List[List[str]]] = {}
    for cid in cluster_ids:
        cur.execute(f"""
            SELECT {TEXT_COL}
            FROM {TABLE_NAME}
            WHERE {CLUSTER_COL} = ? AND {TEXT_COL} IS NOT NULL AND run_id = ?
        """, (cid, run_id))
        texts = [r[0] for r in cur.fetchall()]
        toks_docs = [tokenize(t, stopwords_set) for t in texts]
        toks_docs = [t for t in toks_docs if t]
        docs_by_cluster[cid] = toks_docs

    # Term Frequency (TF)
    tf_by_cluster = {cid: Counter(tok for doc in docs for tok in doc)
                     for cid, docs in docs_by_cluster.items()}

    # Document Frequency (DF)
    df_counter = Counter()
    for cid, tf in tf_by_cluster.items():
        for term in tf:
            df_counter[term] += 1
    n_clusters = len(cluster_ids)

    # Calcula TF-IDF
    tfidf_vectors: Dict[str, Dict[str, float]] = {}
    for cid in cluster_ids:
        tfidf_vectors[cid] = {}
        for term, freq in tf_by_cluster[cid].items():
            df = df_counter[term]
            idf = math.log((n_clusters + 1) / (df + 1)) + 1
            tfidf_vectors[cid][term] = freq * idf

    return cluster_ids, tfidf_vectors


def build_similarity_matrix(cluster_ids: List[str], vectors: Dict[str, Dict[str, float]]) -> List[List[float]]:
    n = len(cluster_ids)
    M = [[0.0]*n for _ in range(n)]
    for i, ci in enumerate(cluster_ids):
        for j, cj in enumerate(cluster_ids):
            if i == j:
                M[i][j] = 1.0
            elif i < j:
                s = _cosine_similarity_sparse(vectors.get(ci, {}), vectors.get(cj, {}))
                s = max(0.0, min(1.0, s))
                M[i][j] = s
                M[j][i] = s
    return M

# ---------- Bloco 3–5: Layout interno (MDS com fallback em grade) ----------
def _make_radius_scale(counts: List[int], min_r: float = 14.0, max_r: float = 42.0):
    cmin, cmax = (min(counts), max(counts)) if counts else (0, 1)
    amin = math.pi * (min_r ** 2); amax = math.pi * (max_r ** 2)
    def radius(c: float) -> float:
        if cmax == cmin:
            area = (amin + amax) / 2.0
        else:
            t = (c - cmin) / (cmax - cmin); t = 0.0 if t < 0 else (1.0 if t > 1 else t)
            area = amin + t * (amax - amin)
        return math.sqrt(area / math.pi)
    return radius

def _sim_to_dist(sim):
    S = np.array(sim, dtype=float)
    S = np.clip(S, 0.0, 1.0)
    np.fill_diagonal(S, 1.0)
    D = 1.0 - S
    np.fill_diagonal(D, 0.0)
    return D

def _classical_mds(D, k=2):
    n = D.shape[0]
    if n == 0: return np.zeros((0, k))
    D2 = D ** 2
    I = np.eye(n); ones = np.ones((n, n)) / n; J = I - ones
    B = -0.5 * (J @ D2 @ J)
    vals, vecs = np.linalg.eigh(B)
    idx = np.argsort(vals)[::-1][:k]
    L = np.diag(np.sqrt(np.maximum(vals[idx], 0)))
    V = vecs[:, idx]
    return V @ L

def _normalize_coords(coords, width, height, padding):
    if coords.shape[0] == 0: return []
    xs = coords[:,0]; ys = coords[:,1] if coords.shape[1] > 1 else np.zeros_like(xs)
    def scale(v, lo, hi):
        vmin, vmax = float(v.min()), float(v.max())
        if vmax - vmin < 1e-12: return np.full_like(v, (lo+hi)/2.0)
        return (v - vmin) / (vmax - vmin) * (hi - lo) + lo
    X = scale(xs, padding, width - padding)
    Y = scale(ys, padding, height - padding)
    return [{"x": float(X[i]), "y": float(Y[i])} for i in range(len(X))]

def _resolve_overlaps(XY, R, width, height, padding=20, max_iter=400, step=0.5):
    n = len(XY)
    xs = np.array([p["x"] for p in XY], dtype=float)
    ys = np.array([p["y"] for p in XY], dtype=float)
    rs = np.array(R, dtype=float)
    for _ in range(max_iter):
        moved = 0
        for i in range(n):
            for j in range(i+1, n):
                dx = xs[j]-xs[i]; dy = ys[j]-ys[i]
                dist = math.hypot(dx,dy); min_dist = rs[i]+rs[j]+2.0
                if dist < 1e-6:
                    theta = (i*0.61 + j*1.27) % (2*math.pi)
                    dx = math.cos(theta); dy = math.sin(theta); dist = 1.0
                if dist < min_dist:
                    overlap = (min_dist - dist)
                    ux, uy = dx/dist, dy/dist; push = overlap*0.5*step
                    xs[i] -= ux*push; ys[i] -= uy*push
                    xs[j] += ux*push; ys[j] += uy*push
                    moved += 1
        # mantém dentro dos limites
        for i in range(n):
            xs[i] = max(padding + rs[i], min(xs[i], width - padding - rs[i]))
            ys[i] = max(padding + rs[i], min(ys[i], height - padding - rs[i]))
        if moved == 0: break
    return [{"x": float(xs[i]), "y": float(ys[i])} for i in range(n)]

def _grid_layout(radii: List[float], width: int, height: int, padding: int) -> List[Dict[str, float]]:
    """Fallback sem NumPy: organiza em grid, evitando sobreposição e respeitando padding."""
    if not radii:
        return []
    n = len(radii)
    cols = max(1, int(math.sqrt(n)))
    gap = 8.0
    cell = max(radii) * 2 + gap
    out = []
    for i in range(n):
        row = i // cols
        col = i % cols
        x = padding + (col + 0.5) * cell
        y = padding + (row + 0.5) * cell
        out.append({"x": float(x), "y": float(y)})
    # normaliza para caber
    max_x = max(p["x"] for p in out); max_y = max(p["y"] for p in out)
    scale_x = (width - 2*padding) / max_x if max_x > 0 else 1.0
    scale_y = (height - 2*padding) / max_y if max_y > 0 else 1.0
    s = min(scale_x, scale_y)
    for p in out:
        p["x"] = padding + (p["x"] * s)
        p["y"] = padding + (p["y"] * s)
    return out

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
    """Retorna clusters enriquecidos com x,y,r. Usa MDS (se NumPy disponível) ou grid (fallback)."""
    counts = [max(0, c.get("count", 0)) for c in clusters]
    rscale = _make_radius_scale(counts, min_r=min_r, max_r=max_r)
    radii = [rscale(c) for c in counts]

    if HAS_NUMPY:
        D = _sim_to_dist(similarity)
        coords = _classical_mds(D, k=2)
        XY = _normalize_coords(coords, width, height, padding)
        XY = _resolve_overlaps(XY, radii, width, height, padding=padding, max_iter=relax_iter, step=relax_step)
    else:
        logging.warning("NumPy não encontrado. Usando layout em grade (fallback). Para MDS, instale: pip install numpy")
        XY = _grid_layout(radii, width, height, padding)

    out = []
    for i, c in enumerate(clusters):
        nc = dict(c)
        nc["x"] = XY[i]["x"]
        nc["y"] = XY[i]["y"]
        nc["r"] = radii[i]
        out.append(nc)
    return out

# ---------- MAIN ----------
def main():
    print("Script iniciou")
    print("DB_PATH:", DB_PATH)
    print("Arquivo existe?", os.path.exists(DB_PATH))
    if not os.path.exists(DB_PATH):
        raise FileNotFoundError(f"Banco de dados não encontrado: {DB_PATH}")

    conn = sqlite3.connect(DB_PATH)
    try:
        # 1) Verificações de schema
        ensure_required_columns(conn)
        ensure_column_exists(conn, TABLE_NAME, KEYWORD_COL, "TEXT")
        run_id = get_ultimo_run_id(conn)
        ensure_viz_columns(conn, run_id)
        clear_keyword_column(conn, run_id)

        # 2) Stopwords
        extracted = [normalize_token(w) for w in parse_stopwords_lines(RAW_STOPWORDS_LINES)]
        stopwords_set = {w for w in extracted if w}

        # 3) Obter último run_id
        run_id = get_ultimo_run_id(conn)
        logging.info(f"Usando apenas registros do último run_id: {run_id}")

        # 4) Ranking TF-IDF por cluster (keywords) → grava
        ranked = compute_cluster_keywords(conn, stopwords_set=stopwords_set, run_id=run_id, top_k=20)
        unique_kw = choose_unique_keyword(ranked, stopwords_set=stopwords_set)
        write_keywords_to_db(conn, unique_kw, run_id)
        for cid, kw in unique_kw.items():
            logging.info(f"Cluster {cid} -> keywordCandidate = '{kw}'")

        # 5) Clusters base (id, name, count, keyword)
        clusters = get_clusters_base(conn, run_id)
        logging.info(f"Clusters base carregados: {len(clusters)}")

        # 6) Similaridade TF-IDF por cluster
        cluster_ids, vectors = build_cluster_tfidf_vectors(conn, stopwords_set=stopwords_set, run_id=run_id)
        similarity = build_similarity_matrix(cluster_ids, vectors)
        logging.info("Matriz de similaridade construída")

        # 7) Reordena clusters para a ordem de cluster_ids
        idx_by_id = {cid: i for i, cid in enumerate(cluster_ids)}
        clusters_sorted = sorted(clusters, key=lambda c: idx_by_id.get(c["id"], 1e9))

        # 8) Layout (MDS ou grid)
        clusters_pos = layout_circles_3_to_5(
            clusters=clusters_sorted,
            similarity=similarity,
            width=1100, height=700, padding=80,
            min_r=14, max_r=42, relax_iter=350, relax_step=0.6
        )
        logging.info(f"clusters_pos gerados: {len(clusters_pos)}")

        # 9) Grava x,y,r no DB (apenas do último run_id)
        cur = conn.cursor()
        for c in clusters_pos:
            cur.execute(
                f"UPDATE {TABLE_NAME} SET {VIZ_X_COL}=?, {VIZ_Y_COL}=?, {VIZ_R_COL}=? WHERE {CLUSTER_COL} = ? AND run_id = ?",
                (float(c["x"]), float(c["y"]), float(c["r"]), c["id"], run_id)
            )
        conn.commit()
        logging.info(f"Posições e raios gravados em {TABLE_NAME}.({VIZ_X_COL},{VIZ_Y_COL},{VIZ_R_COL}) para {len(clusters_pos)} clusters.")

        # 10) Exporta JSON para debug/uso futuro no front
        viz_payload = {
            "clusters": clusters_pos,
            "similarity": similarity,
            "viewport": {"width":1100, "height":700, "padding":80, "min_radius":14, "max_radius":42}
        }
        viz_path = os.path.join(BASE_DIR, "viz_data.json")
        with open(viz_path, "w", encoding="utf-8") as f:
            json.dump(viz_payload, f, ensure_ascii=False, indent=2)
        logging.info(f"JSON de visualização exportado em: {viz_path}")

    except Exception as e:
        logging.error(f"Erro inesperado: {e}", exc_info=True)
    finally:
        conn.close()
        logging.info("Conexão encerrada")

if __name__ == "__main__":
    main()