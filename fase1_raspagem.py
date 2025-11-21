# ================================================
# Fase 1 - Raspagem e estruturação inicial dos dados (com salvamento de run_id)
# ================================================
import os
import sqlite3
from pathlib import Path
from datetime import datetime
from typing import List
import pandas as pd
import logging
import argparse
import uuid

# Importa sua função de raspagem original
from scrapers.scrapers import raspar_dados

# --------------------------
# Configurações
# --------------------------
BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "planilhas.db"
DEFAULT_EXCEL = BASE_DIR / "Coleta.xlsx"

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("fase1")

# --------------------------
# Utilitários
# --------------------------
def now_local_str() -> str:
    """Retorna timestamp local em formato string."""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

# --------------------------
# Banco de dados
# --------------------------
def init_db():
    """
    Cria a tabela planilha_dados se não existir e garante as colunas necessárias.
    Também cria a tabela metadata (para armazenar o último run_id).
    """
    with sqlite3.connect(DB_PATH) as conn:
        cur = conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS planilha_dados (
                id INTEGER PRIMARY KEY,
                run_id TEXT,
                url TEXT,
                portal TEXT,
                titulo TEXT,
                paragrafos TEXT,
                tema_principal TEXT,
                status_processamento TEXT,
                data_raspagem TEXT,
                data_analise TEXT,
                embedding TEXT
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS metadata (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        """)
        conn.commit()
    log.info("[F1] Banco de dados inicializado/verificado com sucesso.")

# --------------------------
# Excel (entrada)
# --------------------------
def ler_links_do_excel(arquivo: Path) -> List[str]:
    """Lê os links do Excel a partir da coluna 'links'."""
    if not arquivo.exists():
        log.error(f"[F1] Arquivo Excel não encontrado: {arquivo}")
        return []
    df = pd.read_excel(arquivo)
    if "links" not in df.columns:
        raise ValueError("A planilha deve conter a coluna 'links'.")
    links = (
        df["links"]
        .dropna()
        .astype(str)
        .str.strip()
        .replace("", pd.NA)
        .dropna()
        .drop_duplicates()
        .tolist()
    )
    log.info(f"[F1] {len(links)} links carregados do Excel.")
    return links

# --------------------------
# Inserção inicial
# --------------------------
def inserir_links_no_banco(links: List[str], run_id: str):
    """Insere os links na tabela planilha_dados com o run_id atual."""
    if not links:
        return
    with sqlite3.connect(DB_PATH) as conn:
        cur = conn.cursor()
        cur.executemany("""
            INSERT INTO planilha_dados (run_id, url, status_processamento)
            VALUES (?, ?, 'pendente')
        """, [(run_id, l) for l in links])
        conn.commit()
    log.info(f"[F1] {len(links)} links inseridos com run_id={run_id}.")

# --------------------------
# Processamento (raspagem)
# --------------------------
def processar_planilha(run_id: str):
    """Executa a raspagem dos links pendentes e preenche os campos no banco."""
    with sqlite3.connect(DB_PATH) as conn:
        cur = conn.cursor()
        cur.execute("""
            SELECT id, url
            FROM planilha_dados
            WHERE status_processamento='pendente' AND run_id=?
            ORDER BY id
        """, (run_id,))
        pendentes = cur.fetchall()
        log.info(f"[F1] {len(pendentes)} registros pendentes para run_id={run_id}.")

        for _id, url in pendentes:
            try:
                dados = raspar_dados(url)
            except Exception as e:
                dados = None
                log.error(f"[F1] Erro em raspar_dados(url={url}): {e}")

            ts = now_local_str()
            if dados and (dados.get("paragrafos") or "").strip():
                cur.execute("""
                    UPDATE planilha_dados
                    SET portal=?,
                        titulo=?,
                        paragrafos=?,
                        tema_principal=?,
                        status_processamento='CONCLUÍDO',
                        data_raspagem=?,
                        data_analise=?
                    WHERE id=?
                """, (
                    (dados.get("portal") or "").strip(),
                    (dados.get("titulo") or "").strip(),
                    (dados.get("paragrafos") or "").strip(),
                    (dados.get("tema_principal") or "").strip(),
                    ts, ts, _id
                ))
                log.info(f"✔ id={_id} concluído")
            else:
                cur.execute("""
                    UPDATE planilha_dados
                    SET status_processamento='erro',
                        data_raspagem=?,
                        data_analise=?
                    WHERE id=?
                """, (ts, ts, _id))
                log.warning(f"⚠ id={_id} sem conteúdo válido")

        conn.commit()
    log.info(f"[F1] Processamento concluído para run_id={run_id}.")

# --------------------------
# Salvamento do run_id
# --------------------------
def salvar_run_id(run_id: str):
    """
    Grava o run_id atual na tabela metadata.
    Protege contra chamadas fora de ordem (sem init_db ou run_id inválido).
    """
    if not run_id or not isinstance(run_id, str) or run_id.strip() == "":
        log.error("[F1] run_id inválido: não foi gerado corretamente.")
        return

    try:
        with sqlite3.connect(DB_PATH) as conn:
            cur = conn.cursor()
            # Garante que a tabela existe mesmo se init_db ainda não tiver sido chamada
            cur.execute("""
                CREATE TABLE IF NOT EXISTS metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT
                )
            """)
            cur.execute("""
                INSERT OR REPLACE INTO metadata (key, value)
                VALUES ('last_run_id', ?)
            """, (run_id.strip(),))
            conn.commit()
            log.info(f"[F1] run_id '{run_id}' salvo com sucesso na tabela metadata.")
    except sqlite3.Error as e:
        log.error(f"[F1] Erro ao salvar run_id: {e}")


# --------------------------
# Exportação (saída)
# --------------------------
def exportar_excel_saida(run_id: str):
    """Exporta os resultados da raspagem para um Excel separado."""
    out = BASE_DIR / f"fase1_saida_{run_id}_{datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}.xlsx"
    with sqlite3.connect(DB_PATH) as conn:
        df = pd.read_sql_query("SELECT * FROM planilha_dados WHERE run_id=? ORDER BY id", conn, params=(run_id,))
    df.to_excel(out, index=False)
    log.info(f"[F1] Excel exportado: {out}")

# --------------------------
# CLI / Main
# --------------------------
def parse_args():
    """Lê argumentos de linha de comando."""
    parser = argparse.ArgumentParser(description="Fase 1 - Raspagem e estruturação inicial dos dados")
    parser.add_argument("--excel", type=str, required=True, help="Caminho para o arquivo Excel de entrada")
    parser.add_argument("--run-id", type=str, help="ID da execução (opcional)")
    return parser.parse_args()

def main():
    # print(f"excel_path: {excel_path}")
    args = parse_args()
    excel_path = Path(args.excel)
    run_id = args.run_id or f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"

    log.info(f"[F1] Iniciando Fase 1 | run_id={run_id} | arquivo={excel_path.name}")

    # 1️⃣ Cria as tabelas necessárias
    init_db()

    # 2️⃣ Lê links
    links = ler_links_do_excel(excel_path)
    if not links:
        log.warning("[F1] Nenhum link válido encontrado no Excel.")
        return

    # 3️⃣ Insere e processa
    inserir_links_no_banco(links, run_id)
    processar_planilha(run_id)

    # 4️⃣ Salva run_id SOMENTE após processamento e init_db
    salvar_run_id(run_id)

    # 5️⃣ Exporta resultados
    exportar_excel_saida(run_id)

main()