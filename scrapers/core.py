from bs4 import BeautifulSoup
import requests

def scrape_head_and_paragraphs(url):
    try:
        # 1. Buscar HTML
        response = requests.get(url, timeout=10)
        response.raise_for_status()  # Verifica erros HTTP

        # 2. Parsear HTML
        soup = BeautifulSoup(response.text, 'lxml')

        # 3. Extrair <head>
        head_data = {
            "title": soup.find('title').get_text() if soup.title else None,
            "meta_description": soup.find('meta', attrs={'name': 'description'})['content'] 
                               if soup.find('meta', attrs={'name': 'description'}) else None,
            "head_full": str(soup.head)  # HTML completo da tag <head>
        }

        # 4. Extrair todos <p>
        paragraphs = [p.get_text(strip=True) for p in soup.find_all('p')]

        return {
            "url": url,
            "head": head_data,
            "paragraphs": paragraphs
        }

    except Exception as e:
        print(f"Erro ao raspar {url}: {str(e)}")
        return None