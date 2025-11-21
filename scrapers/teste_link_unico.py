import time
from bs4 import BeautifulSoup
import requests
from urllib.parse import urlparse
import sqlite3

def get_portal_name(url):
    """Extrai o nome do portal da URL"""
    parsed_url = urlparse(url)
    return parsed_url.netloc.replace("www.", "").split(".")[0].capitalize()

def extract_publish_date(soup):
    """Busca a data de publicação em meta tags comuns"""
    meta_tags = [
        ('meta', {'property': 'article:published_time'}),
        ('meta', {'itemprop': 'datePublished'}),
        ('meta', {'name': 'publish-date'}),
        ('time', {'itemprop': 'datePublished'})
    ]
    
    for tag, attrs in meta_tags:
        element = soup.find(tag, attrs)
        if element and ('content' in element.attrs or element.text.strip()):
            return element.get('content', element.text.strip())
    return None

def dynamic_timeout(url, max_retries=3):
    """Calcula timeout dinâmico com retentativas progressivas"""
    base_timeout = 10  # segundos base
    for attempt in range(max_retries):
        try:
            # Pré-verificação rápida do cabeçalho para estimar tamanho
            head_resp = requests.head(url, timeout=5)
            content_length = int(head_resp.headers.get('Content-Length', 0))
            
            # Calcula timeout baseado no tamanho (1KB = 0.1s de timeout)
            calculated_timeout = max(base_timeout, content_length / 1024 * 0.1)
            
            # Aumenta timeout a cada tentativa
            final_timeout = calculated_timeout * (attempt + 1)
            
            print(f"Tentativa {attempt+1}: Timeout calculado = {final_timeout:.1f}s")
            return final_timeout
            
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError):
            if attempt < max_retries - 1:
                print(f"Timeout na pré-verificação. Tentando novamente...")
                time.sleep(2 ** attempt)  # Backoff exponencial
            else:
                raise

def scrape_article_data(url):
    try:
        # Obtém timeout adaptativo
        timeout = dynamic_timeout(url)
        
        response = requests.get(url, timeout=timeout)
        response.raise_for_status()
        
        soup = BeautifulSoup(response.text, 'lxml')
        
        # Dados principais
        portal = get_portal_name(url)
        publish_date = extract_publish_date(soup)
        title = soup.find('title').get_text() if soup.title else 'Sem título'
        
        # Parágrafos com limite de caracteres
        paragraphs = []
        for p in soup.find_all('p'):
            text = p.get_text(strip=True)
            if text:
                paragraphs.append(text[:500])  # Limite por parágrafo
        
        return {
            "portal": portal,
            "data_publicacao": publish_date,
            "titulo": title,
            "paragrafos": paragraphs
        }
        
    except Exception as e:
        print(f"Erro: {str(e)}")
        return None

def salvar_no_banco(url, dados):
    """Salva os dados no banco de dados SQLite."""
    conexao = sqlite3.connect("resultados.db")
    cursor = conexao.cursor()

    # Inserir os dados na tabela 'artigos'
    cursor.execute("""
    INSERT INTO artigos (url, titulo, descricao, conteudo)
    VALUES (?, ?, ?, ?)
    """, (url, dados['titulo'], dados['data_publicacao'], "\n".join(dados['paragrafos'])))

    conexao.commit()
    conexao.close()
    print("Dados salvos no banco de dados com sucesso!")

# Teste
if __name__ == "__main__":
    test_url = "https://autoesporte.globo.com/servicos/seu-bolso/noticia/2025/02/planejamento-compra-de-carro-juros-alta-2025.ghtml"
    result = scrape_article_data(test_url)
    
    if result:
        # Salvar os dados no banco de dados
        salvar_no_banco(test_url, result)
        
        # Exibir os dados no terminal
        print(f"\nPortal: {result['portal']}")
        print(f"Data: {result['data_publicacao']}")
        print(f"\nTítulo: {result['titulo']}")
        print("\nParágrafos:")
        for idx, p in enumerate(result['paragrafos'], 1):
            print(f"{idx}. {p}")
    else:
        print("Falha na extração")