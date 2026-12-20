"""Roda 1 vez no seu PC: autoriza o seu app no Mercado Livre e gera o primeiro refresh token.

Na pasta do projeto:
    python ferramentas/primeiro_token.py --repo SEU_USUARIO/radar-ml

Com o GitHub CLI (gh) instalado e logado, os segredos vão direto para o GitHub.
Sem ele, o script mostra o refresh token para você colar no GitHub (passo 4 do README).
O script não grava nada no disco.
"""

from __future__ import annotations

import argparse
import getpass
import secrets
import shutil
import subprocess
import sys
import webbrowser
from urllib.parse import parse_qs, urlencode, urlparse

import requests

API = "https://api.mercadolibre.com"
AUTH = "https://auth.mercadolivre.com.br/authorization"


def perguntar(texto: str, padrao: str = "") -> str:
    valor = input(f"{texto}{f' [{padrao}]' if padrao else ''}: ").strip()
    return valor or padrao


def corpo(resposta) -> dict:
    try:
        dados = resposta.json()
        return dados if isinstance(dados, dict) else {"lista": dados}
    except ValueError:
        return {}


def testar(cabecalho: dict) -> bool:
    print("\n3) Testando os dados que o painel usa:")
    tudo_ok = True

    def get(caminho, params=None):
        return requests.get(API + caminho, headers=cabecalho, params=params, timeout=30)

    r = get("/sites/MLB/categories")
    categorias = r.json() if r.status_code == 200 else []
    print(f"   Categorias ................ {'ok' if categorias else f'falhou (HTTP {r.status_code})'}")
    tudo_ok &= bool(categorias)
    cat = categorias[0]["id"] if categorias else "MLB1574"

    r = get(f"/highlights/MLB/category/{cat}")
    conteudo = corpo(r).get("content") or []
    codigo = corpo(r).get("code") or ""
    situacao = "ok" if r.status_code == 200 else f"falhou (HTTP {r.status_code} {codigo})".strip()
    print(f"   Mais vendidos ............. {situacao}")
    tudo_ok &= r.status_code == 200

    r = get("/trends/MLB")
    print(f"   Buscas em alta ............ {'ok' if r.status_code == 200 else f'falhou (HTTP {r.status_code})'}")
    tudo_ok &= r.status_code == 200

    if conteudo:
        e = conteudo[0]
        caminho = {"PRODUCT": f"/products/{e['id']}", "USER_PRODUCT": f"/user-products/{e['id']}"}.get(e.get("type"), f"/items/{e['id']}")
        r = get(caminho)
        nome = corpo(r).get("name") or corpo(r).get("title")
        print(f"   Nome dos produtos ......... {'ok (' + str(nome)[:40] + ')' if nome else f'falhou (HTTP {r.status_code})'}")
        tudo_ok &= bool(nome)

    if not tudo_ok:
        print(
            "\n   Algum teste falhou. Se foi 403, abra o app no DevCenter do Mercado Livre, vá em\n"
            "   Permissões funcionais e ative a leitura ligada a itens, produtos e categorias.\n"
            "   Depois rode este script de novo (o token abaixo ainda serve se você não rodar a coleta)."
        )
    return tudo_ok


def guardar(repo: str | None, client_id: str, client_secret: str, refresh: str) -> None:
    print("\n4) Guardando os segredos:")
    if repo and shutil.which("gh"):
        for nome, valor in (("ML_CLIENT_ID", client_id), ("ML_CLIENT_SECRET", client_secret), ("ML_REFRESH_TOKEN", refresh)):
            subprocess.run(["gh", "secret", "set", nome, "--repo", repo], input=valor, text=True, check=True)
        print(f"   Gravados no GitHub ({repo}): ML_CLIENT_ID, ML_CLIENT_SECRET e ML_REFRESH_TOKEN.")
        print("   Falta só o GH_PAT (passo 4 do README).")
        return
    if repo:
        print("   Não achei o GitHub CLI (gh), então cole os valores à mão.")
    print(
        "   No GitHub: Settings > Secrets and variables > Actions > New repository secret.\n"
        "   Crie ML_CLIENT_ID e ML_CLIENT_SECRET com os valores do DevCenter, e ML_REFRESH_TOKEN com:\n"
    )
    print(f"   {refresh}\n")
    print("   Não compartilhe esse valor. Ele dá acesso de leitura à sua conta pelo app e vale até ser usado.")


def main() -> int:
    p = argparse.ArgumentParser(description="Gera o primeiro refresh token do Mercado Livre para o Radar ML.")
    p.add_argument("--repo", help="SEU_USUARIO/radar-ml: grava os segredos no GitHub usando o gh")
    a = p.parse_args()

    print("Radar ML · primeiro token do Mercado Livre\n")
    client_id = perguntar("APP ID (Client ID) do seu app no DevCenter")
    client_secret = getpass.getpass("Chave secreta (Client Secret), não aparece enquanto você digita: ").strip()
    padrao = f"https://{a.repo.split('/')[0]}.github.io/{a.repo.split('/')[1]}/" if a.repo and "/" in a.repo else ""
    redirect = perguntar("URI de redirect cadastrada no app (exatamente igual)", padrao)
    if not (client_id and client_secret and redirect):
        print("Faltou alguma informação. Nada foi feito.")
        return 1

    estado = secrets.token_urlsafe(16)
    url = f"{AUTH}?{urlencode({'response_type': 'code', 'client_id': client_id, 'redirect_uri': redirect, 'state': estado})}"
    print("\n1) Vou abrir o Mercado Livre no navegador. Entre com a SUA conta e autorize o app.")
    print(f"   Se não abrir sozinho, copie este endereço no navegador:\n   {url}")
    webbrowser.open(url)
    print("\n2) Depois de autorizar, o navegador vai para a sua URI de redirect. A página pode dar erro 404; tudo bem.")
    volta = perguntar("   Cole aqui o endereço COMPLETO que ficou na barra do navegador")
    q = parse_qs(urlparse(volta).query) if "://" in volta else {"code": [volta]}
    code = (q.get("code") or [""])[0]
    if not code:
        print("Não achei o código (code=...) nesse endereço. Rode de novo e cole o endereço inteiro.")
        return 1
    if "state" in q and q["state"][0] != estado:
        print("Esse endereço não é deste pedido (state diferente). Rode de novo.")
        return 1

    r = requests.post(
        f"{API}/oauth/token",
        data={"grant_type": "authorization_code", "client_id": client_id, "client_secret": client_secret,
              "code": code, "redirect_uri": redirect},
        headers={"accept": "application/json", "content-type": "application/x-www-form-urlencoded"},
        timeout=30,
    )
    dados = corpo(r)
    if r.status_code != 200:
        print(f"O Mercado Livre recusou a troca do código (HTTP {r.status_code}): {dados.get('message') or dados.get('error') or 'sem detalhe'}")
        print("O código vale poucos minutos e só uma vez. Confira a URI de redirect e rode de novo.")
        return 1
    if not dados.get("refresh_token"):
        print("Veio sem refresh_token. No DevCenter, ative o escopo offline_access no app e rode de novo.")
        return 1

    testar({"Authorization": f"Bearer {dados['access_token']}"})
    guardar(a.repo, client_id, client_secret, dados["refresh_token"])
    print("\nPronto. Agora siga o passo 5 do README (GitHub Pages) e rode a primeira coleta.")
    print("Importante: não rode a coleta no seu PC depois disso, ou o token guardado no GitHub deixa de valer.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
