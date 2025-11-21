# ============================
# FASE 5 – pt2 (blocos 6..8)
# Integra Fase 4 → Visual
# ============================
import os, glob, json, sqlite3
from typing import Dict, List, Any, Optional

# Matplotlib (prévia PNG, sem GUI)
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Rectangle

# Pandas para ingestão dos arquivos da Fase 4
import pandas as pd

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH   = os.path.join(BASE_DIR, "planilhas.db")

# --- Colunas canônicas ---
PROB_COLS_CANON  = ["muito_negativo","negativo","neutro","positivo","muito_positivo"]
COUNT_COLS_CANON = ["n_muito_negativo","n_negativo","n_neutro","n_positivo","n_muito_positivo"]
PCT_COLS_CANON   = ["pct_muito_negativo","pct_negativo","pct_neutro","pct_positivo","pct_muito_positivo"]

SENTI_LABEL_CANDIDATES = [
    "sentimento_label","sentimento","label_sentimento","classe_sentimento",
    "sentiment_label","label","classe"
]

# Score e cores (sua paleta corrigida)
LABEL_TO_SCORE = {"muito_negativo":-2,"negativo":-1,"neutro":0,"positivo":1,"muito_positivo":2}
SCORE_COLORS = {
    -2:"#D02D2D",  # vermelho
    -1:"#FF8B4E",  # laranja
     0:"#C7C7C7",  # cinza
     1:"#4E79FF",  # azul claro
     2:"#2251A3",  # azul escuro
}
NAME_CANDIDATES = ["keywords","keyword","keywordCandidate","name"]

# ------------------------------------------------
# Utilitários de schema / DB
# ------------------------------------------------
def list_columns(conn, table="planilha_dados")->List[str]:
    cur=conn.cursor(); cur.execute(f"PRAGMA table_info({table})")
    return [r[1] for r in cur.fetchall()]

def column_exists(conn,col,table="planilha_dados")->bool:
    return col in list_columns(conn,table)

def add_column_if_missing(conn,col,coltype,table="planilha_dados"):
    if not column_exists(conn,col,table):
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {coltype}")

# ------------------------------------------------
# 0) Localizar e carregar a Fase 4 mais recente
#    Arquivos aceitos: xlsx, csv, json, parquet
#    Padrão: fase4_sentimentos_*.*
# ------------------------------------------------
def find_latest_fase4_file(directory: str) -> Optional[str]:
    patterns = [
        os.path.join(directory, "fase4_sentimentos_*.xlsx"),
        os.path.join(directory, "fase4_sentimentos_*.csv"),
        os.path.join(directory, "fase4_sentimentos_*.json"),
        os.path.join(directory, "fase4_sentimentos_*.parquet"),
    ]
    files=[]
    for p in patterns: files.extend(glob.glob(p))
    if not files: return None
    files.sort(key=os.path.getmtime, reverse=True)
    return files[0]

def load_fase4_to_temp(conn: sqlite3.Connection, path: str):
    """Carrega a planilha da Fase 4 para tmp_fase4_sentimentos com nomes brutos."""
    ext = os.path.splitext(path)[1].lower()
    if ext==".xlsx":
        df = pd.read_excel(path)
    elif ext==".csv":
        df = pd.read_csv(path)
    elif ext==".json":
        df = pd.read_json(path)
    elif ext==".parquet":
        df = pd.read_parquet(path)
    else:
        raise RuntimeError(f"Extensão não suportada: {ext}")

    # Normaliza cabeçalhos para snake_case simples
    df.columns = (
        df.columns
          .str.strip()
          .str.replace(r"[\s\-]+","_",regex=True)
          .str.replace(r"[^\w]","",regex=True)
          .str.lower()
    )

    # Exigimos pelo menos um identificador
    id_candidates = [c for c in df.columns if c in ("id","id_texto","parent_id","doc_id","item_id")]
    if not id_candidates:
        raise RuntimeError("Fase 4: não encontrei coluna de id (ex.: id, parent_id).")
    if "id" not in df.columns:
        df = df.rename(columns={id_candidates[0]:"id"})

    # Cria tabela temporária e escreve nela
    conn.execute("DROP TABLE IF EXISTS tmp_fase4_sentimentos")
    df.to_sql("tmp_fase4_sentimentos", conn, if_exists="replace", index=False)

# ------------------------------------------------
# 1) Assimilar Fase 4 → planilha_dados
# ------------------------------------------------
def normalize_label_sql(expr: str) -> str:
    """CASE para normalizar rótulos (ing/pt) em canônicos."""
    return f"""
        CASE
          WHEN LOWER(TRIM({expr})) LIKE 'very posit%'  OR LOWER(TRIM({expr})) LIKE 'muito posit%'  THEN 'muito_positivo'
          WHEN LOWER(TRIM({expr})) = 'positive'        OR LOWER(TRIM({expr})) = 'positivo'         THEN 'positivo'
          WHEN LOWER(TRIM({expr})) = 'neutral'         OR LOWER(TRIM({expr})) = 'neutro'           THEN 'neutro'
          WHEN LOWER(TRIM({expr})) = 'negative'        OR LOWER(TRIM({expr})) = 'negativo'         THEN 'negativo'
          WHEN LOWER(TRIM({expr})) LIKE 'very negat%'  OR LOWER(TRIM({expr})) LIKE 'muito negat%'  THEN 'muito_negativo'
          ELSE 'neutro'
        END
    """

def assimilate_phase4_into_planilha(conn: sqlite3.Connection):
    """
    - Lê tmp_fase4_sentimentos (já carregada)
    - Cria colunas canônicas em planilha_dados
    - Copia/deriva: sentimento_label, sentimento_score, probas, contagens, percentuais
    """
    cols = list_columns(conn, "tmp_fase4_sentimentos")
    cols_set = set(cols)

    # mapeia possíveis nomes de colunas vindas da Fase 4
    label_col = None
    for c in ["sentimento_label","sentiment_label","label","classe","classe_sentimento","sentimento"]:
        if c in cols_set:
            label_col = c; break

    score_col = None
    for c in ["sentimento_score","sentiment_score","score","nota"]:
        if c in cols_set:
            score_col = c; break

    # probabilidades (5)
    prob_map = {}
    aliases = {
        "muito_negativo":["muito_negativo","very_negative","veryneg","very_negativo"],
        "negativo":["negativo","negative"],
        "neutro":["neutro","neutral"],
        "positivo":["positivo","positive"],
        "muito_positivo":["muito_positivo","very_positive","verypos","very_positivo"],
    }
    for canon, alist in aliases.items():
        for a in alist:
            if a in cols_set:
                prob_map[canon]=a; break

    # contagens e percentuais
    count_map, pct_map = {}, {}
    for canon in PROB_COLS_CANON:
        c_name = f"n_{canon}"
        p_name = f"pct_{canon}"
        if c_name in cols_set:  count_map[canon]=c_name
        if p_name in cols_set:  pct_map[canon]=p_name

    # Garante colunas na planilha_dados
    add_column_if_missing(conn, "sentimento_label", "TEXT")
    add_column_if_missing(conn, "sentimento_score", "INTEGER")
    for c in PROB_COLS_CANON:  add_column_if_missing(conn, c, "REAL")
    for c in COUNT_COLS_CANON: add_column_if_missing(conn, c, "INTEGER")
    add_column_if_missing(conn, "n_total", "INTEGER")
    for c in PCT_COLS_CANON:   add_column_if_missing(conn, c, "REAL")

    conn.execute("BEGIN")
    try:
        # 1) Label → canônico
        if label_col:
            conn.execute(f"""
                UPDATE planilha_dados
                SET sentimento_label = {normalize_label_sql(f"t.{label_col}") }
                FROM tmp_fase4_sentimentos t
                WHERE t.id = planilha_dados.id
                  AND (planilha_dados.sentimento_label IS NULL OR planilha_dados.sentimento_label='')
            """)
        # 2) Score direto (se houver)
        if score_col:
            conn.execute(f"""
                UPDATE planilha_dados
                SET sentimento_score = CAST(t.{score_col} AS INTEGER)
                FROM tmp_fase4_sentimentos t
                WHERE t.id = planilha_dados.id
                  AND planilha_dados.sentimento_score IS NULL
            """)

        # 3) Probabilidades (5)
        if prob_map:
            sets = []
            for canon in PROB_COLS_CANON:
                src = prob_map.get(canon)
                if src:
                    sets.append(f"{canon} = COALESCE({canon}, CAST(t.{src} AS REAL))")
            if sets:
                conn.execute(f"""
                    UPDATE planilha_dados
                    SET {", ".join(sets)}
                    FROM tmp_fase4_sentimentos t
                    WHERE t.id = planilha_dados.id
                """)

        # 4) Contagens e percentuais
        if count_map:
            sets=[]
            for canon in PROB_COLS_CANON:
                if canon in count_map:
                    sets.append(f"n_{canon} = CAST(t.{count_map[canon]} AS INTEGER)")
            if sets:
                conn.execute(f"""
                    UPDATE planilha_dados
                    SET {", ".join(sets)}
                    FROM tmp_fase4_sentimentos t
                    WHERE t.id = planilha_dados.id
                """)
            # n_total
            conn.execute("""
                UPDATE planilha_dados
                SET n_total = COALESCE(n_muito_negativo,0)+COALESCE(n_negativo,0)+COALESCE(n_neutro,0)+COALESCE(n_positivo,0)+COALESCE(n_muito_positivo,0)
                WHERE n_total IS NULL
            """)

        if pct_map:
            sets=[]
            for canon in PROB_COLS_CANON:
                if canon in pct_map:
                    sets.append(f"pct_{canon} = CAST(t.{pct_map[canon]} AS REAL)")
            if sets:
                conn.execute(f"""
                    UPDATE planilha_dados
                    SET {", ".join(sets)}
                    FROM tmp_fase4_sentimentos t
                    WHERE t.id = planilha_dados.id
                """)

        # 5) Se não veio score, derive do label
        conn.execute("""
            UPDATE planilha_dados
            SET sentimento_score = CASE LOWER(TRIM(sentimento_label))
                WHEN 'muito_negativo' THEN -2
                WHEN 'negativo'       THEN -1
                WHEN 'neutro'         THEN  0
                WHEN 'positivo'       THEN  1
                WHEN 'muito_positivo' THEN  2
                ELSE 0
            END
            WHERE sentimento_score IS NULL AND sentimento_label IS NOT NULL
        """)

        # 6) Se não há pct_* mas há n_*, derive proporção 0..1
        conn.execute("""
            UPDATE planilha_dados
            SET pct_muito_negativo = CASE WHEN n_total>0 THEN 1.0*n_muito_negativo/n_total ELSE pct_muito_negativo END,
                pct_negativo       = CASE WHEN n_total>0 THEN 1.0*n_negativo       /n_total ELSE pct_negativo       END,
                pct_neutro         = CASE WHEN n_total>0 THEN 1.0*n_neutro         /n_total ELSE pct_neutro         END,
                pct_positivo       = CASE WHEN n_total>0 THEN 1.0*n_positivo       /n_total ELSE pct_positivo       END,
                pct_muito_positivo = CASE WHEN n_total>0 THEN 1.0*n_muito_positivo /n_total ELSE pct_muito_positivo END
            WHERE n_total IS NOT NULL
        """)

        conn.execute("COMMIT")
    except:
        conn.execute("ROLLBACK")
        raise

# ------------------------------------------------
# 2) Preparos de cores/nó/cluster e barras
# ------------------------------------------------
def color_from_score(score: Optional[int]) -> str:
    if score is None: return SCORE_COLORS[0]
    return SCORE_COLORS.get(int(score), SCORE_COLORS[0])

def cluster_color_from_mean(mean_score: float) -> str:
    if mean_score is None: return SCORE_COLORS[0]
    rounded = int(round(max(-2, min(2, mean_score))))
    return SCORE_COLORS.get(rounded, SCORE_COLORS[0])

def pick_name(row: sqlite3.Row) -> str:
    for c in NAME_CANDIDATES:
        if c in row.keys():
            val = row[c]
            if val is not None and str(val).strip()!="":
                return str(val).strip()
    return f"item-{row['id']}"

def extract_bar_distribution(row: sqlite3.Row) -> List[float]:
    """Prioridade com verificação de soma>0: pct_* → n_* → probas → one-hot(score)."""
    def _vec(keys):
        return [float(row[k]) if k in row.keys() and row[k] is not None else 0.0 for k in keys]
    def _norm(v):
        s = sum(v)
        return ([x/s for x in v], s)

    # 1) percentuais
    if all(k in row.keys() for k in PCT_COLS_CANON):
        v, s = _norm(_vec(PCT_COLS_CANON))
        if s > 0: return v

    # 2) contagens
    if all(k in row.keys() for k in COUNT_COLS_CANON):
        v, s = _norm(_vec(COUNT_COLS_CANON))
        if s > 0: return v

    # 3) probabilidades do modelo
    if all(k in row.keys() for k in PROB_COLS_CANON):
        v, s = _norm(_vec(PROB_COLS_CANON))
        if s > 0: return v

    # 4) fallback: one-hot pelo score
    idx = { -2:0, -1:1, 0:2, 1:3, 2:4 }.get(int(row["sentimento_score"]) if row["sentimento_score"] is not None else 2, 2)
    v = [0.0]*5
    v[idx] = 1.0
    return v

# ------------------------------------------------
# 4) Construção do payload
# ------------------------------------------------
def build_final_payload(conn: sqlite3.Connection) -> Dict[str, Any]:
    """
    Constrói o payload final para visualização com base nos dados da tabela planilha_dados.
    """
    cur = conn.cursor()
    cur.execute("SELECT * FROM planilha_dados where viz_x is not null and viz_y is not null and viz_r is not null")
    rows = cur.fetchall()
    nodes = []
    for row in rows:
        node = {
            "id": row["id"],
            "x": row["viz_x"],
            "y": row["viz_y"],
            "r": row["viz_r"],
            "color": color_from_score(row["sentimento_score"]),
            "name": pick_name(row),
            "sentiment": extract_bar_distribution(row),
        }
        nodes.append(node)
    return {"nodes": nodes}

def render_preview(
    payload: Dict[str, Any],
    outfile: str,
    figsize=(14, 9),
    bar_height_ratio=0.1,
    max_nodes=800,
    dpi=180,
    invert_y=False
):
    nodes = payload.get("nodes", [])[:max_nodes]

    if not nodes:
        print("[WARN] No nodes to render")
        return

    fig, ax = plt.subplots(figsize=figsize)
    ax.set_aspect("equal")
    ax.axis("off")

    # Compute plot limits
    xs = [node["x"] for node in nodes]
    ys = [node["y"] for node in nodes]
    rs = [node["r"] for node in nodes]
    x_min, x_max = min(xs)-max(rs), max(xs)+max(rs)
    y_min, y_max = min(ys)-max(rs), max(ys)+max(rs)
    ax.set_xlim(x_min, x_max)
    ax.set_ylim(y_min, y_max)
    if invert_y:
        ax.invert_yaxis()

    for node in nodes:
        x, y, r = node["x"], node["y"], node["r"]
        color = node.get("color", "#C7C7C7")
        circle = Circle((x, y), r, color=color, alpha=0.7, ec="black", lw=0.3)
        ax.add_patch(circle)

        # --- Adicione este bloco para mostrar o nome ---
        name = node.get("name", "")
        if name:
            ax.text(
                x, y, name,
                ha="center", va="center",
                fontsize=8,
                fontname="Arial",
                color="black",
                weight="bold",
                alpha=0.85,
                zorder=10,
                clip_on=True,
            )     
        # --- Fim do bloco ---


    plt.savefig(outfile, dpi=dpi, bbox_inches="tight")
    plt.close(fig)
    print(f"[OK] Preview salvo em: {outfile}")

def get_ultimo_run_id(conn):
    cur = conn.cursor()
    cur.execute("SELECT run_id FROM planilha_dados WHERE run_id IS NOT NULL ORDER BY id DESC LIMIT 1")
    row = cur.fetchone()
    return row[0] if row else "sem_runid"

# ------------------------------------------------
## ------------------------------------------------
# 5) MAIN
# ------------------------------------------------
def main():
    print(f"[INFO] Usando DB: {DB_PATH}")
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row  # Add this before you execute the query
    try:
        payload = build_final_payload(conn)  # Ensure build_final_payload is defined or imported
        print(len(payload["nodes"]))
        # try:
        #     cur = conn.cursor()
        #     cur.execute("""
        #         SELECT COUNT(*) 
        #         FROM planilha_dados 
        #         WHERE viz_x IS NULL OR viz_y IS NULL OR viz_r IS NULL
        #     """)
        #     incompletos = cur.fetchone()[0]
        #     if incompletos > 0:
        #         print(f"[ERRO] Existem {incompletos} linhas com dados incompletos nas colunas viz_*.")
        #         print("       Rode/valide a Fase 3 (posicionamento e raios) antes da Fase 5.")
        #         return
        # except sqlite3.OperationalError as e:
        #     print(f"[ERRO] Não foi possível verificar viz_*: {e}")
        #     print("       A tabela planilha_dados pode não existir ou estar com schema diferente.")
        #     return
        # except Exception as e:
        #     print(f"[ERRO] Ocorreu um erro ao verificar os dados incompletos: {e}")
        #     return

        # 2) Construção do payload (integra Fase 4 → Fase 5)
        print("[INFO] Iniciando a geração do payload...")
        try:
            payload = build_final_payload(conn)
        except Exception as e:
            print(f"[ERRO] Falha ao construir o payload: {e}")
            return

        # 3) Sanidade do payload
        n_nodes = len(payload.get("nodes", []))
        print(f"[INFO] Nós no payload: {n_nodes}")
        if n_nodes == 0:
            try:
                cur = conn.cursor()
                cur.execute("SELECT COUNT(*) FROM planilha_dados")
                total = cur.fetchone()[0]
                cur.execute("""
                    SELECT COUNT(*) 
                    FROM planilha_dados
                    WHERE viz_x IS NOT NULL AND viz_y IS NOT NULL AND viz_r IS NOT NULL
                """)
                prontos = cur.fetchone()[0]
                print(f"[DIAG] Linhas totais: {total} | com viz_*: {prontos}")
            except Exception as diag_e:
                print(f"[DIAG] Não foi possível coletar diagnóstico adicional: {diag_e}")
            print("[ERRO] Payload vazio. Verifique a Fase 3 (viz_*).")
            return

        # 4) Salva o payload em JSON
        json_path = os.path.join(BASE_DIR, "fase5_payload.json")
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        print(f"[OK] Payload salvo em: {json_path}")


        # 5) Renderiza a prévia PNG com nome imagem_<runid>.png
        try:
            run_id = get_ultimo_run_id(conn)
            outfile = os.path.join(BASE_DIR, f"imagem_{run_id}.png")
            render_preview(
                payload,
                outfile=outfile,
                figsize=(14, 9),
                bar_height_ratio=0.12,
                max_nodes=800,
                dpi=180,
                invert_y=True
            )
            print(f"[OK] Imagem salva em: {outfile}")
        except Exception as e:
            print(f"[ERRO] Falha ao renderizar a prévia: {e}")
            # Dump mínimo para debug
            try:
                sample = payload["nodes"][0]
                print("[DEBUG] Nó exemplo:", {k: sample.get(k) for k in ["id","x","y","r","color","name"]})
                print("[DEBUG] Sentiment exemplo:", sample.get("sentiment"))
            except Exception:
                pass
            return

    finally:
        conn.close()


if __name__ == "__main__":
    main()
