Cosmo-News
Ferramenta de análise de discursos jornalísticos usando PLN, IA e visualização de dados

Cosmo-News é uma ferramenta digital desenvolvida para analisar grandes volumes de textos, agrupando conteúdos por semelhança semântica e avaliando a lalência emocional de cada bloco narrativo. O objetivo é fornecer uma visualização qualitativa de discursos presentes na web, combinando técnicas avançadas de raspagem, embeddings, clusterização, análise de sentimentos e representação visual.

Pipeline da Ferramenta (Fases 1 a 5.2)

1. Fase 1 – Raspagem
Coleta matérias jornalísticas na web, extrai título, corpo, domínio, data e salva no banco SQLite.

2. Fase 2 – Embeddings
Converte textos padronizados em vetores semânticos usando a API da Hugging Face.

3. Fase 3 – Clusterização
Agrupa notícias semelhantes com DBSCAN/HDBSCAN, realocando outliers e gerando clusters narrativos.

4. Fase 4 – Análise de Sentimentos
Classifica cada texto em um modelo de cinco categorias: muito negativo, negativo, neutro, positivo, muito positivo.

5. Fase 5 – Visualização
Gera dados e gráficos que representam blocos de temas, proximidade semântica, valência emocional e distribuição dos clusters.

Banco de Dados
O arquivo planilhas.db não é versionado no GitHub por ser grande. Para reconstruir o banco, execute:
python criar_banco.py

Configuração de Segredos
Crie o arquivo arquivo.env na pasta raiz do projeto com o seguinte conteúdo:
HUGGINGFACE_API_TOKEN=seu_token_aqui

Instalação e Execução
git clone https://github.com/Solucuras/Cosmo-News.git
cd Cosmo-News
python -m venv .venv
.\.venv\Scripts ctivate
pip install -r requirements.txt
python criar_banco.py
python fase1_raspagem.py
python fase2_embeddings.py
python fase3_clusterizacao.py
python fase4_sentimentos.py
python fase5_1pt_visualizacao.py
python fase5_2pt_visualizacao.py

Estrutura do Repositório
Cosmo-News/
scrapers/
criar_banco.py
fase1_raspagem.py
fase2_embeddings.py
fase3_clusterizacao.py
fase4_sentimentos.py
fase5_1pt_visualizacao.py
fase5_2pt_visualizacao.py
config.json
requirements.txt
README.md
.gitignore

