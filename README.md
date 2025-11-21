Cosmo-News
Ferramenta de análise de discursos jornalísticos usando PLN, IA e visualização de dados

Cosmo-News é uma ferramenta digital desenvolvida para analisar grandes volumes de textos jornalísticos, agrupando conteúdos por semelhança semântica e avaliando a valência emocional de cada bloco narrativo. O objetivo é fornecer uma visualização qualitativa de discursos presentes na web, combinando técnicas avançadas de raspagem, embeddings, clusterização, análise de sentimentos e representação visual.

INSTALAÇÃO E AMBIENTE VIRTUAL
Crie um novo ambiente virtual no computador:
python -m venv .venv

Ative o ambiente virtual:
.\.venv\Scripts\activate

FASE 1 - RASPAGEM
Bibliotecas necessárias:
pip install pandas openpyxl
pip install requests
pip install beautifulsoup4
pip install lxml

Execute:
python fase1_raspagem.py --excel Exemplo.xlsx

FASE 2 - EMBEDDINGS
Bibliotecas:
pip install pandas openpyxl requests python-dotenv sentence-transformers torch numpy

Execute:
python fase2_embeddings.py

FASE 3 - CLUSTERIZAÇÃO
Bibliotecas:
pip install numpy pandas scikit-learn openpyxl

Execute:
python fase3_clusterizacao.py

FASE 4 - SENTIMENTOS
Bibliotecas:
pip install pandas openpyxl requests python-dotenv

Execute:
python fase4_sentimentos.py

FASE 5.1 - VISUALIZAÇÃO SEMÂNTICA
Bibliotecas:
pip install numpy

Execute:
python fase5_1pt_visualizacao.py

FASE 5.2 - VISUALIZAÇÃO FINAL
Bibliotecas:
pip install pandas matplotlib openpyxl

Execute:
python fase5_2pt_visualizacao.py

Execute as fases em sequência para que os dados da fase anterior sejam usados na fase seguinte 
