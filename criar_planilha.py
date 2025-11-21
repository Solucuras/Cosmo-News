"""
criar_banco.py
--------------
Cria a estrutura básica do banco de dados utilizado pela ferramenta Cosmo-News.

Este script NÃO fornece dados reais (para evitar a inclusão de arquivos >100MB),
mas cria todas as tabelas com a estrutura necessária para que o pipeline
(Fases 1 a 5) funcione corretamente.

Uso:
    python criar_banco.py
"""

import sqlite3
import os

DB_PATH = "planilhas.db"


def criar_tabela_planilha_dados(cur):
    cur.execute("""
        CREATE TABLE IF NOT EXISTS planilha_dados (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            titulo TEXT,
            corpo TEXT,
            dominio TEXT,
            url TEXT,
            data_publicacao TEXT,
            data_coleta TEXT,
            cluster_inicial INTEGER,
            cluster_final INTEGER,
            sentimento_label TEXT,
            sentimento_score REAL
        );
    """)


def criar_tabela_embeddings(cur):
    cur.execute("""
        CREATE TABLE IF NOT EXISTS embeddings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            texto_id INTEGER,
            embedding BLOB,
            FOREIGN KEY(texto_id) REFERENCES planilha_dados(id)
        );
    """)


def criar_tabela_clusters(cur):
    cur.execute("""
        CREATE TABLE IF NOT EXISTS clusters (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cluster_id INTEGER,
            texto_id INTEGER,
            distancia REAL,
            FOREIGN KEY(texto_id) REFERENCES planilha_dados(id)
        );
    """)


def criar_tabela_sentimentos(cur):
    cur.execute("""
        CREATE TABLE IF NOT EXISTS sentimentos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            texto_id INTEGER,
            label TEXT,
            score REAL,
            FOREIGN KEY(texto_id) REFERENCES planilha_dados(id)
        );
    """)


def criar_banco(path=DB_PATH):
    # Apaga banco existente para reconstruir (opcional)
    if os.path.exists(path):
        print(f"[INFO] Banco '{path}' já existe. Reconstruindo do zero...")
        os.remove(path)

    conn = sqlite3.connect(path)
    cur = conn.cursor()

    print("[INFO] Criando estrutura do banco de dados...")

    criar_tabela_planilha_dados(cur)
    criar_tabela_embeddings(cur)
    criar_tabela_clusters(cur)
    criar_tabela_sentimentos(cur)

    conn.commit()
    conn.close()

    print(f"[OK] Banco criado com sucesso em '{path}'.")


if __name__ == "__main__":
    criar_banco()
