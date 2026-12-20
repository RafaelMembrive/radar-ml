"""Ajustes do Radar ML. Mude aqui, não no meio do código."""

SITE = "MLB"  # Mercado Livre Brasil
API = "https://api.mercadolibre.com"
AUTH = "https://auth.mercadolivre.com.br/authorization"
FUSO = "America/Sao_Paulo"

# Coleta
NIVEIS = 2  # 1 = só as categorias principais; 2 = principais + subcategorias
CHAMADAS_POR_SEGUNDO = 5.0  # ritmo máximo na API (o coletor espera quando precisa)
TRABALHADORES = 4  # chamadas em paralelo, sempre dentro do ritmo acima
TIMEOUT_S = 20
TENTATIVAS = 4  # novas tentativas em erro de rede, 429 ou 5xx
MAX_NOMES_POR_COLETA = 15000  # o que passar disso fica para a coleta seguinte
TENTATIVAS_NOME = 3  # em quantas coletas um nome que falhou volta a ser pedido
DIAS_ATUALIZAR_CATEGORIAS = 7

# Painel
DIAS_PAINEL = 90  # dias de posição diária enviados ao painel
JANELAS = (7, 30, 90)  # períodos que o painel compara
TOP_LISTA = 10
TOP_MOVIMENTO = 8
MAX_ITENS_SAZONAL = 24
SEMANAS_TENDENCIAS = 26
MAX_BUSCAS_SAZONAL = 24
