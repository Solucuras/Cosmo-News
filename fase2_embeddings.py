# ================================================
# Fase 2 - Geração de Embeddings via API Hugging Face
# ================================================
import os
import sqlite3
import requests
import json
import numpy as np
import textwrap
import logging
from dotenv import load_dotenv
from pathlib import Path
from datetime import datetime
import pandas as pd
import argparse
from sentence_transformers import SentenceTransformer
import torch

# -------------------------
# Configurações globais
# -------------------------
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("fase2")

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "planilhas.db"
ENV_PATH = BASE_DIR / "arquivo.env"

load_dotenv(ENV_PATH)
HF_TOKEN = os.getenv("HUGGINGFACE_API_TOKEN")
if not HF_TOKEN:
    raise ValueError("Token não encontrado no arquivo .env")

MODEL = "intfloat/multilingual-e5-small"
URL = f"https://router.huggingface.co/hf-inference/models/{MODEL}"
HEADERS = {"Authorization": f"Bearer {HF_TOKEN}"}

EMB_TABLE = "embeddings"

# -------------------------
# Utilitários
# -------------------------
def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

def pack_blob(vec: np.ndarray) -> bytes:
    return np.asarray(vec, dtype=np.float32).tobytes()

def has_column(conn: sqlite3.Connection, table: str, col: str) -> bool:
    cur = conn.cursor()
    cur.execute(f"PRAGMA table_info({table})")
    return any(r[1] == col for r in cur.fetchall())

# -------------------------
# Schema idempotente e tolerante
# -------------------------
def ensure_schema(conn: sqlite3.Connection):
    cur = conn.cursor()

    # 1) cria tabela embeddings se não existir (sem índice ainda)
    cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (EMB_TABLE,))
    if not cur.fetchone():
        cur.execute(f"""
            CREATE TABLE {EMB_TABLE}(
                id INTEGER PRIMARY KEY,
                run_id TEXT,
                dim INTEGER NOT NULL,
                vector BLOB NOT NULL,
                model TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        conn.commit()

    # 2) garante coluna run_id (se a tabela veio de versão antiga)
    if not has_column(conn, EMB_TABLE, "run_id"):
        log.warning(f"[F2] Adicionando coluna run_id à tabela {EMB_TABLE}.")
        cur.execute(f"ALTER TABLE {EMB_TABLE} ADD COLUMN run_id TEXT")
        conn.commit()

    # 3) cria índice em run_id somente após a coluna existir
    cur.execute(f"PRAGMA index_list({EMB_TABLE})")
    idxs = {r[1] for r in cur.fetchall()}
    idx_name = f"idx_{EMB_TABLE}_run"
    if idx_name not in idxs:
        cur.execute(f"CREATE INDEX {idx_name} ON {EMB_TABLE}(run_id)")
        conn.commit()

    # 4) garante coluna embedding em planilha_dados (compat)
    if not has_column(conn, "planilha_dados", "embedding"):
        cur.execute("ALTER TABLE planilha_dados ADD COLUMN embedding TEXT")
        conn.commit()

# -------------------------
# Diagnóstico rápido do funil (F1 -> F2)
# -------------------------
def diagnosticar_banco(conn: sqlite3.Connection, run_id: str | None):
    cur = conn.cursor()

    where_run = ""
    params = ()
    if has_column(conn, "planilha_dados", "run_id") and run_id:
        where_run = "WHERE run_id = ?"
        params = (run_id,)

    def count(sql, p=params):
        cur.execute(sql, p)
        return cur.fetchone()[0]

    total = count(f"SELECT COUNT(*) FROM planilha_dados {where_run}")
    concl = count(f"""
        SELECT COUNT(*) FROM planilha_dados
        {where_run} {'AND' if where_run else 'WHERE'} UPPER(TRIM(status_processamento)) IN ('CONCLUÍDO','CONCLUIDO')
    """)
    txtok = count(f"""
        SELECT COUNT(*) FROM planilha_dados
        {where_run} {'AND' if where_run else 'WHERE'} paragrafos IS NOT NULL AND TRIM(paragrafos)!=''
    """)
    emb_pend = count(f"""
        SELECT COUNT(*) FROM planilha_dados
        {where_run} {'AND' if where_run else 'WHERE'} (embedding IS NULL OR LENGTH(TRIM(embedding))=0)
    """)

    log.info(f"[F2][DIAG] total={total} | concluídos={concl} | texto_ok={txtok} | sem_embedding={emb_pend}")

# -------------------------
# HF API
# -------------------------
def gerar_embedding_api(texto: str):
    """
    Envia o texto para a API Hugging Face e retorna o embedding gerado.
    """
    try:
        log.info(f"[F2] Enviando texto para a API: {texto[:80]}...")

        # payload = {
        #     "inputs": input_texts,
        #     "parameters": {
        #         "wait_for_model": True  # Optional: Wait if the model is loading
        #     }
        # }

        # r = requests.post(
        #     URL,
        #     headers=HEADERS,
        #     json=payload,  # Certifique-se de usar "inputs"
        #     timeout=60
        # )
        # r.raise_for_status()
        # data = r.json()

        model = SentenceTransformer("intfloat/multilingual-e5-small")

        data = model.encode(["passage: " + texto], convert_to_tensor=True)

        if isinstance(data, torch.Tensor):
            # Converte tensor → numpy
            data = data.detach().cpu().numpy()
            data = data.tolist()

        # Verifica se a resposta é válida
        if isinstance(data, list) and len(data) > 0 and isinstance(data[0], list):
            vec = np.asarray(data, dtype=np.float32).mean(axis=0)

            # L2-normalização (boa prática com E5)
            norm = np.linalg.norm(vec)
            if norm > 0:
                vec = vec / norm

            return vec.astype(np.float32)

        log.error(f"[F2] Resposta inesperada da API (esperava lista de listas): {str(data)[:200]}")
        return None

    except requests.exceptions.HTTPError as e:
        log.error(f"[F2] Erro HTTP ao gerar embedding: {e}")
    except requests.exceptions.RequestException as e:
        log.error(f"[F2] Erro de conexão ao gerar embedding: {e}")
    except Exception as e:
        log.error(f"[F2] Erro inesperado ao gerar embedding: {e}")
    return None

def padronizar_texto(texto: str, max_len: int = 1000) -> str:
    """
    Padroniza o texto antes de enviá-lo para a API.
    - Remove espaços extras.
    - Remove caracteres não imprimíveis.
    - Limita o tamanho do texto.
    """
    if not texto:
        return ""

    # Remove espaços extras
    texto = " ".join(texto.split())

    # Remove caracteres não imprimíveis
    texto = "".join(c for c in texto if c.isprintable())

    # Limita o tamanho do texto
    if len(texto) > max_len:
        texto = texto[:max_len]

    return texto

def selecionar_pendentes(conn: sqlite3.Connection, run_id: str | None):
    """
    Seleciona os textos pendentes de processamento no banco de dados.
    """
    cur = conn.cursor()
    where = [
        "UPPER(TRIM(status_processamento)) IN ('CONCLUÍDO','CONCLUIDO')",
        "paragrafos IS NOT NULL",
        "TRIM(paragrafos)!=''",
        "(embedding IS NULL OR LENGTH(TRIM(embedding))=0)"
    ]
    params = []
    if has_column(conn, "planilha_dados", "run_id") and run_id:
        where.append("run_id = ?")
        params.append(run_id)
    sql = f"SELECT id, paragrafos FROM planilha_dados WHERE {' AND '.join(where)} ORDER BY id"
    pendentes = cur.execute(sql, params).fetchall()

    # Log para verificar os textos pendentes
    for _id, texto in pendentes[:5]:  # Mostra os primeiros 5 textos
        log.info(f"[F2] Texto pendente (ID {_id}): {texto[:50]}...")

    return pendentes

def gerar_embedding_paragrafo(texto: str, max_len: int = 500):
    """
    Processa o texto, padroniza e envia para a API para gerar o embedding.
    """
    texto = padronizar_texto(texto, max_len)
    if not texto or texto.isspace(): # Adicionar isspace() para robustez
        log.warning(f"[F2] Texto vazio após padronização (ID desconhecido). Ignorando.")
        return None

    log.info(f"[F2] Texto final para geração de embedding: {texto[:80]}...")
    return gerar_embedding_api(texto)

# -------------------------
# Seleção & Escrita
# -------------------------
def selecionar_pendentes(conn: sqlite3.Connection, run_id: str | None):
    cur = conn.cursor()
    where = [
        "UPPER(TRIM(status_processamento)) IN ('CONCLUÍDO','CONCLUIDO')",
        "paragrafos IS NOT NULL",
        "TRIM(paragrafos)!=''",
        "(embedding IS NULL OR LENGTH(TRIM(embedding))=0)"
    ]
    params = []
    if has_column(conn, "planilha_dados", "run_id") and run_id:
        where.append("run_id = ?")
        params.append(run_id)
    sql = f"SELECT id, paragrafos FROM planilha_dados WHERE {' AND '.join(where)} ORDER BY id"
    return cur.execute(sql, params).fetchall()

def salvar_embedding(conn: sqlite3.Connection, _id: int, emb: np.ndarray, run_id: str):
    """
    Salva o embedding gerado no banco de dados.
    """
    cur = conn.cursor()
    cur.execute("UPDATE planilha_dados SET embedding=? WHERE id=?", (json.dumps(emb.tolist()), _id))
    cur.execute(
        f"""INSERT INTO {EMB_TABLE}(id, run_id, dim, vector, model, created_at)
            VALUES (?,?,?,?,?,?)
            ON CONFLICT(id) DO UPDATE SET
                run_id=excluded.run_id,
                dim=excluded.dim,
                vector=excluded.vector,
                model=excluded.model,
                created_at=excluded.created_at
        """,
        (_id, run_id, emb.shape[0], pack_blob(emb), MODEL, now_str())
    )
    conn.commit()
    print("embedding salvo!")

# -------------------------
# Exportação (sempre)
# -------------------------
def exportar_excel_fase2(conn: sqlite3.Connection, run_id: str | None):
    ts = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    out_path = BASE_DIR / f"fase2_saida_{run_id or 'global'}_{ts}.xlsx"

    if has_column(conn, "planilha_dados", "run_id") and run_id:
        df_pd = pd.read_sql_query("SELECT * FROM planilha_dados WHERE run_id=? ORDER BY id", conn, params=(run_id,))
        df_emb = pd.read_sql_query(f"SELECT * FROM {EMB_TABLE} WHERE run_id=? ORDER BY id", conn, params=(run_id,))
    else:
        df_pd = pd.read_sql_query("SELECT * FROM planilha_dados ORDER BY id", conn)
        df_emb = pd.read_sql_query(f"SELECT * FROM {EMB_TABLE} ORDER BY id", conn)

    # Cálculo dos totais
    total = len(df_pd)
    processados = df_pd['embedding'].notnull().sum() if 'embedding' in df_pd.columns else 0
    pct = (processados / total * 100) if total > 0 else 0

    # Cria DataFrame de resumo
    df_resumo = pd.DataFrame({
        "Total": [total],
        "Processados": [processados],
        "Porcentagem": [f"{pct:.2f}%"]
    })

    with pd.ExcelWriter(out_path, engine="openpyxl") as w:
        df_pd.to_excel(w, index=False, sheet_name="planilha_dados")
        df_emb.to_excel(w, index=False, sheet_name="embeddings")
        df_resumo.to_excel(w, index=False, sheet_name="Resumo")

    log.info(f"[F2] Excel exportado em: {out_path}")
    log.info(f"[F2] Processados: {processados} de {total} ({pct:.2f}%)")

# -------------------------
# CLI / Main
# -------------------------
def diagnosticar_banco(conn: sqlite3.Connection, run_id: str | None):
    cur = conn.cursor()

    where_run = ""
    params = ()
    if has_column(conn, "planilha_dados", "run_id") and run_id:
        where_run = "WHERE run_id = ?"
        params = (run_id,)

    def count(sql, p=params):
        cur.execute(sql, p)
        return cur.fetchone()[0]

    total = count(f"SELECT COUNT(*) FROM planilha_dados {where_run}")
    concl = count(f"""
        SELECT COUNT(*) FROM planilha_dados
        {where_run} {'AND' if where_run else 'WHERE'} UPPER(TRIM(status_processamento)) IN ('CONCLUÍDO','CONCLUIDO')
    """)
    txtok = count(f"""
        SELECT COUNT(*) FROM planilha_dados
        {where_run} {'AND' if where_run else 'WHERE'} paragrafos IS NOT NULL AND TRIM(paragrafos)!=''
    """)
    emb_pend = count(f"""
        SELECT COUNT(*) FROM planilha_dados
        {where_run} {'AND' if where_run else 'WHERE'} (embedding IS NULL OR LENGTH(TRIM(embedding))=0)
    """)

    log.info(f"[F2][DIAG] total={total} | concluídos={concl} | texto_ok={txtok} | sem_embedding={emb_pend}")

def parse_args():
    """
    Analisa os argumentos da linha de comando.
    """
    p = argparse.ArgumentParser(description="Fase 2 - Embeddings (HF API)")
    p.add_argument("--db-path", default=str(DB_PATH), help="Caminho para o banco de dados SQLite.")
    p.add_argument("--run-id", default=os.environ.get("TCC_RUN_ID"), help="ID da execução (opcional).")
    return p.parse_args()

def limpar_embeddings(conn, run_id=None):
    cur = conn.cursor()
    if run_id:
        cur.execute("UPDATE planilha_dados SET embedding=NULL WHERE run_id=?", (run_id,))
        cur.execute("DELETE FROM embeddings WHERE run_id=?", (run_id,))
    else:
        cur.execute("UPDATE planilha_dados SET embedding=NULL")
        cur.execute("DELETE FROM embeddings")
    conn.commit()
    log.info("[F2] Embeddings antigos removidos.")

def get_ultimo_run_id(conn):
    cur = conn.cursor()
    cur.execute("SELECT run_id FROM planilha_dados WHERE run_id IS NOT NULL ORDER BY id DESC LIMIT 1")
    row = cur.fetchone()
    return row[0] if row else None

def main():
    """
    Função principal para a Fase 2 - Geração de Embeddings via API Hugging Face.
    """
    args = parse_args()
    db_path = args.db_path or DB_PATH

    # Conexão com o banco de dados
    conn = sqlite3.connect(db_path)
    try:
        # Busca o último run_id se não foi passado por argumento
        run_id = args.run_id
        if not run_id:
            run_id = get_ultimo_run_id(conn)
            log.info(f"[F2] Usando último run_id encontrado: {run_id}")

        log.info(f"[F2] Iniciando | db={db_path} | run_id={run_id or '(todos)'} | modelo={MODEL}")

        # Limpa embeddings antigos ANTES de tudo
        limpar_embeddings(conn, run_id)

        # Garantir que o esquema do banco de dados está correto
        ensure_schema(conn)

        # Diagnóstico inicial do banco de dados
        diagnosticar_banco(conn, run_id)

        # Selecionar textos pendentes para processamento
        pendentes = selecionar_pendentes(conn, run_id)
        log.info(f"[F2] Textos pendentes: {len(pendentes)}")

        # Processar textos pendentes
        ok, fail = 0, 0
        for _id, texto in pendentes:
            log.info(f"[F2] Processando texto pendente (ID {_id}): {texto[:80]}...")
            embedding = gerar_embedding_paragrafo(texto)
            if embedding is not None:
                salvar_embedding(conn, _id, embedding, run_id or "global")
                ok += 1
            else:
                fail += 1

        log.info(f"[F2] Finalizado | OK={ok} | Falhas={fail}")

    except Exception as e:
        log.error(f"[F2] Erro inesperado: {e}", exc_info=True)

    finally:
        # Exporta o Excel mesmo se travar ou der erro
        try:
            exportar_excel_fase2(conn, run_id)
        except Exception as e:
            log.error(f"[F2] Falha ao exportar Excel no finally: {e}", exc_info=True)
        conn.close()
        log.info("[F2] Conexão encerrada.")

main()