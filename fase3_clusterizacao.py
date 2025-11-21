import os
import sqlite3
import json
import logging
from datetime import datetime

import numpy as np
import pandas as pd
from sklearn.decomposition import PCA
from sklearn.preprocessing import normalize
from sklearn.metrics.pairwise import cosine_similarity
from sklearn.cluster import OPTICS

# =============================
# Configuração de logging
# =============================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)

# =============================
# Parâmetros
# =============================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "planilhas.db")
SIMILARIDADE_MINIMA = 0.25  # 25%
XI = 0.02
MIN_SAMPLES = 2
PCA_COMPONENTS = 50  # ajuste conforme seu volume de dados

# =============================
# Utilidades de banco
# =============================
def tabela_existe(conn, nome_tabela: str) -> bool:
    cur = conn.cursor()
    cur.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?;",
        (nome_tabela,)
    )
    return cur.fetchone() is not None

def colunas_tabela(conn, nome_tabela: str):
    cur = conn.cursor()
    cur.execute(f"PRAGMA table_info({nome_tabela})")
    return {row[1] for row in cur.fetchall()}

def garantir_colunas_clusters():
    """Garante que as colunas cluster_optics e cluster_final existam em planilha_dados."""
    with sqlite3.connect(DB_PATH) as conn:
        if not tabela_existe(conn, "planilha_dados"):
            raise RuntimeError("Tabela 'planilha_dados' não existe. Verifique as fases anteriores.")

        existentes = colunas_tabela(conn, "planilha_dados")
        cur = conn.cursor()
        alterou = False

        if "cluster_optics" not in existentes:
            cur.execute("ALTER TABLE planilha_dados ADD COLUMN cluster_optics INTEGER")
            alterou = True

        if "cluster_final" not in existentes:
            cur.execute("ALTER TABLE planilha_dados ADD COLUMN cluster_final INTEGER")
            alterou = True

        if alterou:
            conn.commit()
            logging.info("Colunas de cluster garantidas/criadas em 'planilha_dados'.")

        # Índice para acelerar consultas da fase 4
        try:
            cur.execute("CREATE INDEX IF NOT EXISTS idx_planilha_cluster_final ON planilha_dados(cluster_final)")
            conn.commit()
        except Exception as e:
            logging.warning(f"Não foi possível criar índice em cluster_final: {e}")

# =============================
# Funções de clusterização
# =============================
def carregar_embeddings():
    """Carrega embeddings do banco SQLite como arrays NumPy, apenas do último run_id."""
    with sqlite3.connect(DB_PATH) as conn:
        # Descobre o maior run_id presente
        cur = conn.cursor()
        cur.execute("SELECT MAX(run_id) FROM planilha_dados WHERE embedding IS NOT NULL")
        ultimo_run_id = cur.fetchone()[0]
        if ultimo_run_id is None:
            raise RuntimeError("Nenhum registro com embedding encontrado em 'planilha_dados'.")

        df = pd.read_sql_query(
            "SELECT id, embedding, run_id FROM planilha_dados WHERE embedding IS NOT NULL AND run_id = ?",
            conn,
            params=(ultimo_run_id,)
        )

    logging.info(f"Carregados {len(df)} registros para run_id={ultimo_run_id}")
    logging.info(f"run_id únicos carregados: {df['run_id'].unique()}")

    if df.empty:
        raise RuntimeError("Nenhum registro com embedding encontrado para o último run_id em 'planilha_dados'.")

    # Converter JSON -> np.array, ignorar linhas inválidas
    def parse_embedding(x):
        try:
            arr = np.array(json.loads(x), dtype=float)
            return arr
        except Exception:
            return None

    df["embedding"] = df["embedding"].apply(parse_embedding)
    df = df.dropna(subset=["embedding"]).reset_index(drop=True)

    if df.empty:
        raise RuntimeError("Todos os embeddings estavam inválidos ou vazios.")

    logging.info(f"{len(df)} embeddings carregados após validação (run_id={ultimo_run_id}).")
    return df
    
def clusterizar_optics(X: np.ndarray):
    """Executa OPTICS com normalização + PCA para reduzir ruído e custo."""
    # Normalizar (norma L2)
    X_norm = normalize(X)

    # PCA (mantém estrutura global, acelera OPTICS)
    n_comp = min(PCA_COMPONENTS, X_norm.shape[1], X_norm.shape[0] - 1)  # seguro p/ amostras < componentes
    if n_comp < 2:
        # em casos extremos, pule PCA
        X_reduced = X_norm
        logging.info("Amostra muito pequena: PCA não aplicado.")
    else:
        pca = PCA(n_components=n_comp, random_state=42)
        X_reduced = pca.fit_transform(X_norm)

    # OPTICS
    clusterer = OPTICS(min_samples=MIN_SAMPLES, xi=XI, metric="euclidean")
    labels = clusterer.fit_predict(X_reduced)

    clusters_unicos = set(labels)
    clusters_validos = [c for c in clusters_unicos if c != -1]
    logging.info(
        f"Clusterização inicial → clusters={len(clusters_validos)}, outliers={list(labels).count(-1)}, xi={XI}"
    )
    return labels

def realocar_outliers(df: pd.DataFrame, labels: np.ndarray):
    """Realoca outliers (-1) se similaridade coseno com centróide de algum cluster ≥ SIMILARIDADE_MINIMA."""
    df = df.copy()
    df["cluster_optics"] = labels
    df["cluster_final"] = labels.copy()

    # centróides (média dos vetores do cluster)
    clusters_validos = [c for c in set(labels) if c != -1]
    if not clusters_validos:
        logging.info("Nenhum cluster válido encontrado. Todos permanecerão como outliers (-1).")
        return df

    centroides = {
        c: np.mean(df.loc[df["cluster_optics"] == c, "embedding"].tolist(), axis=0)
        for c in clusters_validos
    }

    outliers_mask = df["cluster_optics"] == -1
    if outliers_mask.any():
        for idx, row in df[outliers_mask].iterrows():
            emb = row["embedding"].reshape(1, -1)
            melhor_cluster, melhor_sim = None, 0.0

            for c, centroide in centroides.items():
                sim = cosine_similarity(emb, centroide.reshape(1, -1))[0, 0]
                if sim > melhor_sim:
                    melhor_sim = sim
                    melhor_cluster = c

            if melhor_sim >= SIMILARIDADE_MINIMA:
                df.at[idx, "cluster_final"] = melhor_cluster

    n_outliers_final = int((df["cluster_final"] == -1).sum())
    n_clusters_final = len(set(df["cluster_final"])) - (1 if -1 in set(df["cluster_final"]) else 0)
    logging.info(f"Após realocação → clusters={n_clusters_final}, outliers={n_outliers_final}")
    return df

# =============================
# Persistência
# =============================
def salvar_resultados(df: pd.DataFrame):
    """Atualiza clusterizações no SQLite e exporta Excel de controle."""
    # Garantir colunas no banco antes de gravar
    garantir_colunas_clusters()

    # Excel de controle
    agora = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    excel_path = os.path.join(BASE_DIR, f"fase3_clusters_{agora}.xlsx")
    df_export = df[["id", "cluster_optics", "cluster_final"]].copy()
    df_export.to_excel(excel_path, index=False)
    logging.info(f"Excel exportado em: {excel_path}")

    # Atualização no banco (executemany para eficiência)
    registros = [
        (int(row.cluster_optics), int(row.cluster_final), int(row.id))
        for row in df_export.itertuples(index=False)
    ]
    with sqlite3.connect(DB_PATH) as conn:
        cur = conn.cursor()
        cur.executemany(
            """
            UPDATE planilha_dados
               SET cluster_optics = ?, cluster_final = ?
             WHERE id = ?
            """,
            registros
        )
        conn.commit()
    logging.info("Banco atualizado com clusters.")

# =============================
# Execução principal
# =============================
def main():
    garantir_colunas_clusters()  # também no início para fase 4 não falhar caso pare aqui
    df = carregar_embeddings()
    X = np.vstack(df["embedding"].values)

    labels = clusterizar_optics(X)
    df = realocar_outliers(df, labels)
    salvar_resultados(df)

if __name__ == "__main__":
    main()

