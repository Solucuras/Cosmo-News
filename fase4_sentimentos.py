# -*- coding: utf-8 -*-
"""
Fase 4 — Classificação de Sentimentos (TabularisAI, arquivo.env)
Requisito: limpar colunas APÓS verificar a população de cluster_final.
Fluxo:
  1) Carrega token exatamente como na Fase 2 (arquivo.env).
  2) Garante esquema do banco.
  3) Verifica população de cluster_final (gate): se vazio, ABORTA sem limpar.
  4) Faz warm-up do modelo com backoff/timeout.
  5) (Log) sanity-check.
  6) Limpa colunas de sentimento (idempotência, agora com segurança).
  7) Classifica, calcula estatísticas e exporta Excel.
"""

import os
import re
import json
import time
import random
import sqlite3
import logging
import requests
import pandas as pd
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv
from requests.exceptions import ReadTimeout, ConnectionError

# ==============================
# Logging
# ==============================
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

# ==============================
# Caminhos / ENV (mesmo padrão da Fase 2)
# ==============================
BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / "arquivo.env"
DB_PATH = BASE_DIR / "planilhas.db"

# Token exatamente como na Fase 2
load_dotenv(ENV_PATH)
HF_TOKEN = os.getenv("HUGGINGFACE_API_TOKEN")
if not HF_TOKEN:
    raise ValueError("Token não encontrado no arquivo.env. Defina HUGGINGFACE_API_TOKEN=")

# ==============================
# Config HF / Modelo
# ==============================
MODEL = "tabularisai/multilingual-sentiment-analysis"
URL = f"https://router.huggingface.co/hf-inference/models/{MODEL}"
HEADERS = {"Authorization": f"Bearer {HF_TOKEN}"}

# Rede e robustez
CONNECT_TIMEOUT = 10         # s
READ_TIMEOUT   = 180        # s
MAX_RETRIES    = 6
BACKOFF_BASE   = 1.6
BACKOFF_MAX_SLEEP = 60      # s
TEXT_MAXLEN    = 1024
DEBUG_RAW_PATH = BASE_DIR / "debug_hf_response.json"
DEBUG_PRINT_FIRST = 5

SESSION = requests.Session()

# ==============================
# Classes e normalização (-2..2)
# ==============================
CLASSES = ["Very Negative", "Negative", "Neutral", "Positive", "Very Positive"]
CLASS_TO_SCORE = {c: i - 2 for i, c in enumerate(CLASSES)}
ALIAS = {
    "verynegative": "Very Negative",
    "negative": "Negative",
    "neutral": "Neutral",
    "positive": "Positive",
    "verypositive": "Very Positive",
    "1star": "Very Negative",
    "2stars": "Negative",
    "3stars": "Neutral",
    "4stars": "Positive",
    "5stars": "Very Positive",
    "negativ": "Negative",
    "positiv": "Positive",
}

# ==============================
# Banco
# ==============================
def _conn():
    return sqlite3.connect(str(DB_PATH))

def tabela_existe(conn, nome: str) -> bool:
    cur = conn.cursor()
    cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?;", (nome,))
    return cur.fetchone() is not None

def colunas_tabela(conn, nome: str):
    cur = conn.cursor()
    cur.execute(f"PRAGMA table_info({nome})")
    return {row[1] for row in cur.fetchall()}

def garantir_esquema():
    with _conn() as conn:
        if not tabela_existe(conn, "planilha_dados"):
            raise RuntimeError("Tabela 'planilha_dados' não existe. Verifique as fases anteriores.")
        existentes = colunas_tabela(conn, "planilha_dados")
        cur = conn.cursor()
        alterou = False
        if "sentimento_label" not in existentes:
            cur.execute("ALTER TABLE planilha_dados ADD COLUMN sentimento_label TEXT")
            alterou = True
        if "sentimento_score" not in existentes:
            cur.execute("ALTER TABLE planilha_dados ADD COLUMN sentimento_score INTEGER")
            alterou = True
        if "cluster_final" not in existentes:
            cur.execute("ALTER TABLE planilha_dados ADD COLUMN cluster_final INTEGER")
            alterou = True
        if alterou:
            conn.commit()
        try:
            cur.execute("CREATE INDEX IF NOT EXISTS idx_planilha_cluster_final ON planilha_dados(cluster_final)")
            cur.execute("CREATE INDEX IF NOT EXISTS idx_planilha_sent_label ON planilha_dados(sentimento_label)")
            conn.commit()
        except Exception:
            pass

def checar_populacao_clusters(min_nonnull: int = 1) -> dict:
    with _conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM planilha_dados")
        total = cur.fetchone()[0]
        try:
            cur.execute("SELECT COUNT(*) FROM planilha_dados WHERE cluster_final IS NOT NULL")
            com_cluster = cur.fetchone()[0]
        except sqlite3.OperationalError:
            com_cluster = 0
    info = {
        "total_registros": total,
        "registros_com_cluster_final": com_cluster,
        "clusters_ok": com_cluster >= min_nonnull
    }
    if info["clusters_ok"]:
        logging.info(f"Registros com cluster_final: {com_cluster}/{total}")
    else:
        logging.warning("cluster_final ainda não está populada. "
                        "Este script NÃO limpará as colunas de sentimento nem seguirá adiante.")
    return info

def limpar_colunas_sentimento():
    with _conn() as conn:
        cur = conn.cursor()
        cur.execute("""
            UPDATE planilha_dados
               SET sentimento_label = NULL,
                   sentimento_score = NULL
        """)
        conn.commit()
    logging.info("Colunas de sentimento limpas (todas as linhas).")

# ==============================
# Parser/normalização do retorno HF
# ==============================
def _canonical(label: str) -> str | None:
    if label in CLASSES:
        return label
    key = re.sub(r"[^a-z0-9]+", "", str(label).lower())
    return ALIAS.get(key)

def _zip_labels_scores_dict(d: dict):
    labels = d.get("labels")
    scores = d.get("scores")
    if isinstance(labels, list) and isinstance(scores, list) and len(labels) == len(scores):
        pairs = []
        for lab, sc in zip(labels, scores):
            try:
                scf = float(sc)
            except Exception:
                scf = 0.0
            canon = _canonical(lab) or lab
            pairs.append((canon, scf))
        return pairs
    return []

def _decode_hf_output(data):
    if isinstance(data, dict) and "error" in data:
        return []
    if isinstance(data, dict):
        return _zip_labels_scores_dict(data)
    if not isinstance(data, list) or len(data) == 0:
        return []
    if isinstance(data[0], list):
        inner = data[0]
        if len(inner) > 0 and isinstance(inner[0], dict) and "labels" in inner[0] and "scores" in inner[0]:
            return _zip_labels_scores_dict(inner[0])
        data = inner
    if len(data) > 0 and isinstance(data[0], dict):
        if "labels" in data[0] and "scores" in data[0]:
            return _zip_labels_scores_dict(data[0])
        pairs = []
        for item in data:
            label = item.get("label") or item.get("entity_group")
            if label is None:
                continue
            try:
                score = float(item.get("score", 0.0))
            except Exception:
                score = 0.0
            lab_up = str(label).upper()
            if lab_up.startswith("LABEL_"):
                try:
                    idx = int(lab_up.split("_")[1])
                    if 0 <= idx < len(CLASSES):
                        label = CLASSES[idx]
                except Exception:
                    pass
            canon = _canonical(label) or label
            pairs.append((canon, score))
        return pairs
    return []

# ==============================
# Cliente HF com warm-up e backoff
# ==============================
def _sleep_backoff(attempt: int, extra: float = 0.0):
    base = min(BACKOFF_MAX_SLEEP, BACKOFF_BASE ** attempt)
    jitter = random.uniform(0.0, 1.0)
    time.sleep(base + jitter + extra)

def _hf_post(payload, save_raw=False):
    last_dumped = False
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = SESSION.post(
                URL, headers=HEADERS, json=payload,
                timeout=(CONNECT_TIMEOUT, READ_TIMEOUT)
            )
            status = resp.status_code
            try:
                data = resp.json()
            except Exception:
                data = {"error": f"non-json response (status={status})"}

            if save_raw and not last_dumped:
                try:
                    DEBUG_RAW_PATH.write_text(
                        json.dumps({"status": status, "data": data}, ensure_ascii=False),
                        encoding="utf-8"
                    )
                    last_dumped = True
                except Exception:
                    pass

            if 200 <= status < 300:
                return data

            if status == 409 or (isinstance(data, dict) and "estimated_time" in data):
                est = float(data.get("estimated_time", 10))
                logging.warning(f"Modelo carregando (409). Aguardando ~{est:.1f}s...")
                _sleep_backoff(attempt, extra=min(est + 1.5, 30))
                continue

            if status in (429, 503):
                logging.warning(f"HTTP {status} (tentativa {attempt}/{MAX_RETRIES}). Backoff...")
                _sleep_backoff(attempt)
                continue

            logging.warning(f"HTTP {status}: {data}. Tentativa {attempt}/{MAX_RETRIES}.")
            _sleep_backoff(attempt)

        except (ReadTimeout, ConnectionError) as e:
            logging.error(f"Rede/timeout: {e} (t{attempt}/{MAX_RETRIES})")
            _sleep_backoff(attempt)

        except Exception as e:
            logging.error(f"Erro inesperado: {e} (t{attempt}/{MAX_RETRIES})")
            _sleep_backoff(attempt)

    return {"error": "max_retries_exceeded"}

def warmup_model() -> bool:
    payload = {
        "inputs": "ok",
        "parameters": {"return_all_scores": True},
        "options": {"wait_for_model": True, "use_cache": True},
    }
    data = _hf_post(payload, save_raw=True)
    ok = isinstance(data, (list, dict)) and not (isinstance(data, dict) and "error" in data)
    if ok:
        logging.info("Warm-up do modelo concluído com sucesso.")
    else:
        logging.error(f"Falha no warm-up: {data}")
    return ok

# ==============================
# Sanity-check (log informativo)
# ==============================
def sanity_check_log():
    casos = [
        "Excelente atendimento, comida maravilhosa, recomendo demais!",
        "Péssima experiência, atendimento horrível e comida fria.",
        "O restaurante fica aberto de segunda a sexta."
    ]
    logging.info(f"[SANITY] Modelo: {MODEL}")
    vistos = []
    for i, txt in enumerate(casos, 1):
        label, score = classificar_sentimento(txt, want_raw=(i == 1))
        vistos.append(label)
        logging.info(f"[SANITY] '{txt[:60]}...' -> {label} ({score})")
    if not (("Positive" in vistos or "Very Positive" in vistos) and ("Negative" in vistos or "Very Negative" in vistos)):
        logging.warning("[SANITY] O modelo não distinguiu polaridades no teste. "
                        "Confira debug_hf_response.json e o token, se isso não refletir a realidade.")

# ==============================
# Classificação e processamento
# ==============================
def classificar_sentimento(texto: str, want_raw=False):
    payload = {
        "inputs": (texto or "")[:TEXT_MAXLEN],
        "parameters": {"return_all_scores": True},
        "options": {"wait_for_model": True, "use_cache": True},
    }
    data = _hf_post(payload, save_raw=want_raw)
    pairs = _decode_hf_output(data)
    if not pairs:
        return "Neutral", 0
    best_label, _ = max(pairs, key=lambda kv: kv[1])
    label_final = _canonical(best_label) or (best_label if best_label in CLASSES else "Neutral")
    score_final = CLASS_TO_SCORE.get(label_final, 0)
    return label_final, score_final

def processar_sentimentos(batch_limit: int | None = None):
    with _conn() as conn:
        cur = conn.cursor()
        sql = """
            SELECT id, paragrafos
              FROM planilha_dados
             WHERE paragrafos IS NOT NULL
        """
        if batch_limit:
            sql += f" LIMIT {int(batch_limit)}"
        cur.execute(sql)
        itens = cur.fetchall()
        if not itens:
            logging.info("Nenhum registro com texto para classificação de sentimento.")
            return 0

        upd = []
        for i, (_id, texto) in enumerate(itens):
            label, score = classificar_sentimento(texto or "", want_raw=(i == 0))
            if i < DEBUG_PRINT_FIRST:
                logging.info(f"[DEBUG] id={_id} -> {label} ({score})")
            upd.append((label, int(score), int(_id)))

        cur.executemany(
            """
            UPDATE planilha_dados
               SET sentimento_label = ?, sentimento_score = ?
             WHERE id = ?
            """,
            upd
        )
        conn.commit()
        logging.info(f"Processados {len(upd)} registros para sentimento.")
        return len(upd)

# ==============================
# Estatísticas e exportação
# ==============================
def calcular_distribuicao():
    with _conn() as conn:
        df = pd.read_sql("""
            SELECT id, cluster_final, sentimento_label, sentimento_score
              FROM planilha_dados
             WHERE sentimento_label IS NOT NULL
        """, conn)

    if df.empty:
        colunas = ["id", "cluster_final", "sentimento_label", "sentimento_score"]
        return (pd.DataFrame(columns=colunas),
                pd.DataFrame(columns=["cluster_final", "sentimento_label", "count", "percent"]),
                pd.DataFrame(columns=["cluster_final", "media_sentimento"]))

    if df["cluster_final"].isna().any():
        df["cluster_final"] = df["cluster_final"].astype("Int64")
    else:
        df["cluster_final"] = df["cluster_final"].astype(int)

    dist = (
        df.groupby(["cluster_final", "sentimento_label"], as_index=False)
          .size()
          .rename(columns={"size": "count"})
    )
    dist["percent"] = dist["count"] / dist.groupby("cluster_final")["count"].transform("sum") * 100

    media = (
        df.groupby("cluster_final", as_index=False)["sentimento_score"]
          .mean()
          .rename(columns={"sentimento_score": "media_sentimento"})
    )

    return df, dist, media

def exportar_excel(df_links, df_stats, df_media):
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = BASE_DIR / f"fase4_sentimentos_{ts}.xlsx"
    with pd.ExcelWriter(path) as writer:
        df_links.to_excel(writer, sheet_name="links_classificados", index=False)
        df_stats.to_excel(writer, sheet_name="distribuicao_clusters", index=False)
        df_media.to_excel(writer, sheet_name="media_clusters", index=False)
    logging.info(f"Arquivo exportado: {path}")

# ==============================
# Execução principal
# ==============================
if __name__ == "__main__":
    logging.info(f"Modelo: {MODEL}")
    garantir_esquema()

    # (3) Gate de cluster_final: só seguimos se já estiver populada
    info = checar_populacao_clusters(min_nonnull=1)
    if not info["clusters_ok"]:
        raise SystemExit("Abortado: 'cluster_final' ainda não está populada. "
                         "Finalize a etapa de clusterização antes de rodar a Fase 4.")

    # (4) Warm-up ANTES de limpar (evita apagar dados se a API estiver fora)
    if not warmup_model():
        raise SystemExit("Abortado: o endpoint HF não respondeu após tentativas com backoff.")

    # (5) Sanity-check (log informativo)
    sanity_check_log()

    # (6) Idempotência: limpar colunas de sentimento
    limpar_colunas_sentimento()

    # (7) Classificação
    processar_sentimentos(batch_limit=None)

    # (8) Estatísticas + export
    df_links, df_stats, df_media = calcular_distribuicao()
    exportar_excel(df_links, df_stats, df_media)

    # Alerta pós-processamento (detecta cenário suspeito)
    if not df_links.empty:
        pct_neutro = (df_links["sentimento_label"].eq("Neutral").sum() / len(df_links)) * 100
        if pct_neutro >= 95:
            logging.warning(f"Alerta: {pct_neutro:.1f}% dos documentos saíram 'Neutral'. "
                            f"Confira debug_hf_response.json e o token se isso não refletir o conteúdo.")
    logging.info("Fase 4 concluída com checagem de cluster e idempotência.")

