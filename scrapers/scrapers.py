import sqlite3
import requests
from bs4 import BeautifulSoup
from urllib.parse import urlparse

def extrair_portal(url):
    """Extrai o nome do portal de uma URL."""
    dominio = urlparse(url).netloc  # Extrai o domínio da URL
    if dominio.startswith("www."):  # Remove o 'www.' se existir
        dominio = dominio[4:]
    partes = dominio.split('.')
    if len(partes) > 2:  # Lida com subdomínios como 'www12.senado.leg.br'
        return partes[-3].capitalize()  # Retorna o terceiro nível do domínio
    return partes[-2].capitalize()  # Retorna o segundo nível do domínio

def raspar_dados(url):
    try:
        response = requests.get(url, timeout=15)
        soup = BeautifulSoup(response.text, 'lxml')
        
        dados = {
            "portal": extrair_portal(url),
            "titulo": soup.title.get_text() if soup.title else None,
            "paragrafos": "\n".join([p.get_text(strip=True) for p in soup.find_all('p')]),
        }
        return dados
    except Exception as e:
        print(f"Erro ao raspar {url}: {str(e)}")
        return None

def salvar_dados_no_banco(dados):
    """Salva ou atualiza os dados raspados no banco de dados SQLite."""
    conexao = sqlite3.connect("planilhas.db")
    cursor = conexao.cursor()

    # Verificar se o registro já existe
    cursor.execute("SELECT COUNT(*) FROM dados_raspados WHERE url = ?", (dados['url'],))
    existe = cursor.fetchone()[0]

    if existe:
        # Atualizar o registro existente
        cursor.execute("""
        UPDATE dados_raspados
        SET portal = ?, titulo = ?, paragrafos = ?
        WHERE url = ?
        """, (dados['portal'], dados['titulo'], dados['paragrafos'], dados['url']))
        print("Registro atualizado com sucesso!")
    else:
        # Inserir um novo registro
        cursor.execute("""
        INSERT INTO dados_raspados (portal, titulo, paragrafos, url)
        VALUES (?, ?, ?, ?)
        """, (dados['portal'], dados['titulo'], dados['paragrafos'], dados['url']))
        print("Novo registro inserido com sucesso!")

    conexao.commit()
    conexao.close()

if __name__ == "__main__":
    url_teste = "https://blogdantasbarreto.com.br/pe-nas-mesas/"  # Substitua por uma URL válida para teste
    resultado = raspar_dados(url_teste)
    if resultado:
        print("Dados raspados com sucesso:")
        print(resultado)
    else:
        print("Falha ao raspar os dados.")