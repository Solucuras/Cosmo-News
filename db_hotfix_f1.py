import sqlite3, os, sys

DB_PATH = os.path.join(os.path.dirname(__file__), "planilhas.db")

REQUIRED_COLS = [
    ("run_id", "TEXT"),
    ("url", "TEXT"),
    ("portal", "TEXT"),
    ("titulo", "TEXT"),
    ("paragrafos", "TEXT"),
    ("tema_principal", "TEXT"),
    ("status_processamento", "TEXT"),
    ("data_raspagem", "TEXT"),
    ("data_analise", "TEXT"),
    # futuras fases:
    ("embedding", "TEXT"),
    ("cluster_optics", "INTEGER"),
    ("cluster_final", "INTEGER"),
    ("sentimento_label", "TEXT"),
    ("sentimento_score", "REAL"),
    ("viz_x", "REAL"),
    ("viz_y", "REAL"),
    ("viz_r", "REAL"),
    ("keywordCandidate", "TEXT"),
]

def has_table(cur, name):
    cur.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,))
    return cur.fetchone() is not None

def columns(cur, table):
    cur.execute(f"PRAGMA table_info({table})")
    return {r[1] for r in cur.fetchall()}

def indexes(cur, table):
    cur.execute(f"PRAGMA index_list({table})")
    return {r[1] for r in cur.fetchall()}

def main():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    # 1) Garante a tabela mínima
    if not has_table(cur, "planilha_dados"):
        cur.execute("CREATE TABLE planilha_dados (id INTEGER PRIMARY KEY)")
        conn.commit()

    # 2) Adiciona colunas que faltam
    existing = columns(cur, "planilha_dados")
    added = []
    for name, coltype in REQUIRED_COLS:
        if name not in existing:
            cur.execute(f"ALTER TABLE planilha_dados ADD COLUMN {name} {coltype}")
            added.append(name)
    if added:
        conn.commit()
        print("[HOTFIX] Colunas adicionadas:", ", ".join(added))
    else:
        print("[HOTFIX] Nenhuma coluna nova necessária.")

    # 3) Índice em run_id (só depois de a coluna existir)
    idxs = indexes(cur, "planilha_dados")
    if "idx_planilha_run" not in idxs:
        cur.execute("CREATE INDEX idx_planilha_run ON planilha_dados(run_id)")
        conn.commit()
        print("[HOTFIX] Índice idx_planilha_run criado.")
    else:
        print("[HOTFIX] Índice idx_planilha_run já existe.")

    # 4) Índice UNIQUE em url (opcional; pode falhar se houver duplicatas antigas)
    if "idx_planilha_url_unique" not in idxs:
        try:
            cur.execute("CREATE UNIQUE INDEX idx_planilha_url_unique ON planilha_dados(url)")
            conn.commit()
            print("[HOTFIX] Índice único em url criado.")
        except sqlite3.OperationalError as e:
            print("[HOTFIX] UNIQUE(url) não criado (prováveis duplicatas):", e)

    # 5) Print final de verificação
    print("[HOTFIX] Colunas atuais:", sorted(columns(cur, "planilha_dados")))
    print("[HOTFIX] Índices atuais:", sorted(indexes(cur, "planilha_dados")))

    conn.close()

if __name__ == "__main__":
    main()
