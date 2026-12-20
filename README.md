# Radar ML

Painel dos **mais vendidos do Mercado Livre Brasil**, por categoria, com histórico próprio para descobrir **em que época cada produto sai mais** e ter estoque pronto antes da temporada.

- **Todo dia** o GitHub coleta, pela API oficial do Mercado Livre, o top 20 de mais vendidos de cada categoria (as principais e as subcategorias).
- **Toda semana** guarda também as buscas em alta (lista de 50 termos do ML).
- **No celular** você abre o painel: busca por categoria, períodos de 7, 30 e 90 dias, produtos subindo e em queda, gráfico de posição, buscas em alta e o mapa de época por mês.

Custo: zero. Roda no GitHub Actions e no GitHub Pages, de graça para repositório público.

## Antes de começar: o que os dados são e o que não são

- **Não é quantidade vendida.** O Mercado Livre publica só a posição (1º a 20º) de cada categoria. O painel transforma a posição em **força no ranking** (0 a 100): 100 = 1º lugar todos os dias, 5 = 20º todo dia, 0 = fora do top 20. É uma estimativa relativa, boa para comparar e ver tendência, não para calcular estoque em unidades.
- **O histórico começa no dia 1.** A sazonalidade própria só fica completa com 12 meses de coleta. Até lá, cada produto e cada busca tem um link para 5 anos de Google Trends, que mostra a época de procura desde já.
- **"Menos vendidos" não existe na API** (e não ajudaria: são milhões de anúncios sem venda). No lugar, o painel mostra **em queda** e **saiu do top 20**, que é o sinal para não encalhar estoque.
- **Só entra o top 20 de cada categoria.** Produtos de nicho que vendem bem, mas abaixo do 20º lugar, não aparecem.
- Ranking alto também quer dizer **concorrência forte**. Use o painel para achar a época e a demanda; antes de comprar estoque, confira preço, margem, frete e quantos vendedores já disputam o produto.

## Onde fica cada arquivo

```
radar-ml/
├── README.md                     este guia
├── requirements.txt              bibliotecas Python (requests, tzdata)
├── .gitignore
├── .github/workflows/coletar.yml agenda diária: coleta, salva o histórico e publica o painel
├── coletor/
│   ├── config.py                 ajustes (ritmo de chamadas, níveis de categoria, períodos)
│   ├── ml_api.py                 conversa com a API do Mercado Livre e renova o token
│   ├── coletar.py                coleta do dia
│   └── agregar.py                monta os números do painel
├── docs/                         o painel (index.html, app.js, estilo.css)
├── dados/                        histórico que a coleta grava (não mexa à mão)
├── ferramentas/primeiro_token.py roda 1 vez no seu PC para autorizar o app
└── testes/                       testes com uma API simulada e a prévia com dados fictícios
```

## Configuração (uma vez, cerca de 1 hora)

Troque `SEU_USUARIO` pelo seu usuário do GitHub em todos os passos.

### Passo 1: criar o repositório no GitHub

1. Crie uma conta em github.com, se ainda não tiver.
2. Clique em **New repository**, dê o nome `radar-ml`, marque **Public** e crie.
3. Envie os arquivos deste projeto. O jeito mais simples: na página do repositório, **Add file › Upload files**, arraste **o conteúdo** da pasta `radar-ml` (as pastas `.github`, `coletor`, `docs` etc., não a pasta `radar-ml` em si) e clique em **Commit changes**.
   - Confira se o arquivo `.github/workflows/coletar.yml` subiu. Se não aparecer, crie-o em **Add file › Create new file** com esse nome exato e cole o conteúdo.
   - Quem usa git: `git clone`, copie os arquivos para dentro, `git add .`, `git commit -m "Radar ML"`, `git push`.

### Passo 2: criar o app no Mercado Livre

No DevCenter do Mercado Livre (developers.mercadolivre.com.br), entre com a **sua conta** e crie uma aplicação. Os nomes dos campos podem variar um pouco:

- **Nome e descrição:** qualquer um, por exemplo "Radar ML (uso pessoal)".
- **URI de redirect:** `https://SEU_USUARIO.github.io/radar-ml/` (exatamente assim, com a barra no fim).
- **Escopos:** leitura (read) e **offline_access**. O offline_access é o que gera o refresh token; sem ele a coleta automática não funciona. Escrita não é necessária: o app só lê.
- **Permissões funcionais:** ative a leitura das ligadas a itens/publicações, produtos/catálogo e categorias. Se algo faltar, o passo 3 avisa com erro 403 e você volta aqui.

Ao salvar, anote o **APP ID (Client ID)** e a **chave secreta (Client Secret)**.

### Passo 3: gerar o primeiro token (no seu PC)

1. Instale o Python 3.10 ou mais novo (python.org). No Windows, marque "Add Python to PATH".
2. Extraia este projeto numa pasta, abra o terminal nela e rode:
   ```
   pip install -r requirements.txt
   python ferramentas/primeiro_token.py --repo SEU_USUARIO/radar-ml
   ```
3. Informe o APP ID e a chave secreta. O navegador abre o Mercado Livre: entre e autorize o app. Depois, copie o endereço que ficou na barra do navegador (a página pode dar 404, tudo bem) e cole no terminal.
4. O script testa categorias, mais vendidos, buscas em alta e nomes de produtos. Se algum der 403, ajuste as permissões funcionais (passo 2) e rode de novo.
5. Se você tiver o GitHub CLI (`gh`) instalado e logado, o script já grava os segredos no GitHub. Se não, ele mostra o refresh token para você colar no passo 4.

**Depois disso, não rode a coleta no seu PC.** O refresh token do Mercado Livre só pode ser usado uma vez; se o PC usar, o que está no GitHub deixa de valer (aí é só repetir este passo).

### Passo 4: segredos no GitHub

No repositório: **Settings › Secrets and variables › Actions › New repository secret**. São 4:

| Nome | Valor |
|---|---|
| `ML_CLIENT_ID` | APP ID do passo 2 |
| `ML_CLIENT_SECRET` | chave secreta do passo 2 |
| `ML_REFRESH_TOKEN` | o refresh token do passo 3 |
| `GH_PAT` | token do GitHub criado abaixo |

**Por que o `GH_PAT`:** a cada coleta o Mercado Livre entrega um refresh token novo e invalida o anterior. A coleta precisa de permissão para guardar o novo no segredo `ML_REFRESH_TOKEN`. Para criar:

1. github.com › sua foto › **Settings › Developer settings › Personal access tokens › Fine-grained tokens › Generate new token**.
2. **Repository access:** *Only select repositories* › `radar-ml`.
3. **Permissions › Repository permissions › Secrets:** *Read and write*. Nada além disso.
4. **Expiration:** a mais longa que o GitHub oferecer. Anote a data: quando vencer, gere outro e troque o segredo.
5. Gere, copie e salve como `GH_PAT`.

A coleta confere os 4 segredos **antes** de usar o token do Mercado Livre. Se faltar algum, ela para sem gastar nada.

### Passo 5: ligar o GitHub Pages

**Settings › Pages › Build and deployment › Source: GitHub Actions.**

### Passo 6: primeira coleta

**Actions › Coletar mais vendidos › Run workflow.** A primeira coleta demora mais (de 20 a 60 minutos), porque busca o nome de milhares de produtos pela primeira vez. Depois disso ela roda sozinha todo dia às 06:23 (horário de Brasília) e leva poucos minutos.

### Passo 7: abrir no celular

Abra `https://SEU_USUARIO.github.io/radar-ml/` no Chrome do Android e use **⋮ › Adicionar à tela inicial** para ter um atalho como se fosse um app.

## O que esperar com o tempo

| Coleta | O que o painel já mostra |
|---|---|
| 1º dia | Mais vendidos de cada categoria, buscas em alta da semana |
| 14 dias | Subindo e em queda na visão de 7 dias; maiores altas da semana na tela inicial |
| 60 dias | Comparação na visão de 30 dias |
| 3 meses | Mapa de época por mês (produtos e buscas) |
| 6 meses | Comparação na visão de 90 dias |
| 12 meses | Um ciclo completo: dá para ver o que sobe em cada temporada |

## Manutenção

No dia a dia, nada. Quando uma coleta falha, o GitHub normalmente avisa por e-mail e o painel mostra um aviso no topo.

- **"O Mercado Livre recusou o token":** refaça o passo 3 e atualize `ML_REFRESH_TOKEN`. Acontece se a coleta ficar mais de 6 meses parada, se você rodar a coleta no PC ou se trocar a chave secreta do app.
- **"Faltam segredos" ou "GH_PAT não tem acesso":** o `GH_PAT` venceu ou perdeu a permissão. Gere outro (passo 4).
- **Erro 403 nas categorias:** falta uma permissão funcional no app (passo 2).
- **Erro 429:** muitas chamadas por segundo. Diminua `CHAMADAS_POR_SEGUNDO` em `coletor/config.py`.
- **Agendamento desligado:** o GitHub desliga agendamentos de repositório público após 60 dias sem atividade. Como a coleta grava dados todo dia, isso só acontece se ela falhar por 2 meses seguidos; para religar, abra **Actions › Coletar mais vendidos › Enable workflow**.

## Ajustes

Em `coletor/config.py`:

- `NIVEIS = 1` coleta só as categorias principais (mais rápido, menos detalhe).
- `CHAMADAS_POR_SEGUNDO` controla o ritmo na API.
- `JANELAS`, `TOP_LISTA`, `TOP_MOVIMENTO` mudam os períodos e o tamanho das listas do painel.

## Testar sem o Mercado Livre

```
python -m testes.teste_pipeline
python -m testes.demo
python -m http.server 8000 --directory _demo
```

O primeiro roda os testes com uma API simulada. Os dois últimos geram e abrem em `http://localhost:8000` uma prévia do painel com **um ano de dados fictícios**.

## Privacidade e segurança

- O repositório é público: o histórico (rankings públicos do Mercado Livre) fica visível para quem tiver o link. Nenhum dado da sua conta, vendas ou clientes é coletado.
- As chaves ficam nos segredos do GitHub, que são criptografados e não aparecem nos registros da coleta.
- Com escopo só de leitura (passo 2), o app não consegue anunciar, alterar nem comprar nada na sua conta.
