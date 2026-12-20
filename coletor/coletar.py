"""Coleta diária do Radar ML.

Roda no GitHub Actions e grava em dados/:
- categorias.json                      categorias de 1º e 2º nível (atualizadas toda semana)
- historico/AAAA/AAAA-MM-DD.json.gz    top 20 mais vendidos de cada categoria no dia
- nomes.tsv                            nome e link de cada produto que já apareceu
- tendencias/AAAA-Wss.json             buscas em alta da semana (geral e por categoria principal)
- coletas.jsonl                        uma linha por coleta, com contagens e erros
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import config
from .ml_api import ClienteML, ErroToken, renovar_token


class ErroColeta(RuntimeError):
    pass


def hoje_sp() -> str:
    return datetime.now(ZoneInfo(config.FUSO)).date().isoformat()


def semana_iso(dia: date) -> str:
    ano, semana, _ = dia.isocalendar()
    return f"{ano}-W{semana:02d}"


def _codigo(status, corpo) -> str:
    detalhe = ""
    if isinstance(corpo, dict):
        detalhe = corpo.get("code") or corpo.get("error") or corpo.get("message") or ""
    return f"{status} {detalhe}".strip() if status else "sem resposta"


def _limpo(texto) -> str:
    return " ".join(str(texto or "").replace("\t", " ").split())


def _salvar_texto(arq: Path, texto: str) -> None:
    arq.parent.mkdir(parents=True, exist_ok=True)
    tmp = arq.with_name(arq.name + ".tmp")
    tmp.write_text(texto, encoding="utf-8")
    tmp.replace(arq)


def _salvar_json(arq: Path, dados) -> None:
    _salvar_texto(arq, json.dumps(dados, ensure_ascii=False, indent=1) + "\n")


def _salvar_gz(arq: Path, dados) -> None:
    arq.parent.mkdir(parents=True, exist_ok=True)
    bruto = json.dumps(dados, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    tmp = arq.with_name(arq.name + ".tmp")
    with open(tmp, "wb") as f, gzip.GzipFile(fileobj=f, mode="wb", mtime=0) as gz:
        gz.write(bruto)
    tmp.replace(arq)


# ---------------------------------------------------------------- categorias


def carregar_categorias(cli: ClienteML, base: Path, hoje: str) -> list[dict]:
    arq = base / "categorias.json"
    antigo = json.loads(arq.read_text("utf-8")) if arq.exists() else None
    if antigo and antigo.get("categorias"):
        idade = (date.fromisoformat(hoje) - date.fromisoformat(antigo["atualizado"])).days
        if 0 <= idade < config.DIAS_ATUALIZAR_CATEGORIAS:
            return antigo["categorias"]

    status, raiz = cli.get(f"/sites/{config.SITE}/categories")
    if status != 200 or not isinstance(raiz, list) or not raiz:
        if antigo and antigo.get("categorias"):
            print(f"Aviso: não consegui atualizar as categorias ({_codigo(status, raiz)}); uso a lista anterior.")
            return antigo["categorias"]
        raise ErroColeta(f"Não consegui listar as categorias do {config.SITE} ({_codigo(status, raiz)}).")

    principais = [
        {"id": str(c["id"]), "nome": _limpo(c["name"]), "pai": None, "nivel": 1}
        for c in raiz
        if isinstance(c, dict) and c.get("id") and c.get("name")
    ]
    filhos_antigos: dict[str, list] = {}
    for c in (antigo or {}).get("categorias", []):
        if c.get("nivel") == 2:
            filhos_antigos.setdefault(c["pai"], []).append(c)

    todas = list(principais)
    if config.NIVEIS >= 2:

        def filhos(c):
            st, det = cli.get(f"/categories/{c['id']}")
            if st == 200 and isinstance(det, dict):
                return [
                    {"id": str(f["id"]), "nome": _limpo(f["name"]), "pai": c["id"], "nivel": 2}
                    for f in det.get("children_categories") or []
                    if isinstance(f, dict) and f.get("id") and f.get("name")
                ]
            return filhos_antigos.get(c["id"], [])

        with ThreadPoolExecutor(config.TRABALHADORES) as ex:
            for lista in ex.map(filhos, principais):
                todas.extend(lista)

    _salvar_json(arq, {"atualizado": hoje, "categorias": todas})
    return todas


# ---------------------------------------------------------------- mais vendidos


def coletar_mais_vendidos(cli: ClienteML, categorias: list[dict]) -> tuple[dict, dict, int]:
    """Top 20 de cada categoria. Devolve (ranking, erros, quantas sem ranking)."""
    ranking: dict[str, list] = {}
    erros: dict[str, str] = {}
    vazias = 0

    def uma(c):
        st, corpo = cli.get(f"/highlights/{config.SITE}/category/{c['id']}")
        if st == 200 and isinstance(corpo, dict):
            itens = [
                [e["position"], str(e["id"]), str(e.get("type") or "")]
                for e in corpo.get("content") or []
                if isinstance(e, dict) and e.get("id") and isinstance(e.get("position"), int)
            ]
            itens.sort(key=lambda x: x[0])
            return c["id"], itens, None
        if st == 404:  # a categoria não tem ranking publicado
            return c["id"], [], None
        return c["id"], None, _codigo(st, corpo)

    with ThreadPoolExecutor(config.TRABALHADORES) as ex:
        for cid, itens, erro in ex.map(uma, categorias):
            if itens is None:
                erros[cid] = erro
            else:
                ranking[cid] = itens
                vazias += 0 if itens else 1
    return ranking, erros, vazias


# ---------------------------------------------------------------- nomes


def tipo_por_id(id_: str, tipo: str) -> str:
    if tipo in ("ITEM", "PRODUCT", "USER_PRODUCT"):
        return tipo
    return "USER_PRODUCT" if id_.startswith(config.SITE + "U") else "ITEM"


def ler_nomes(arq: Path) -> dict[str, dict]:
    nomes: dict[str, dict] = {}
    if arq.exists():
        for linha in arq.read_text("utf-8").splitlines():
            partes = linha.split("\t")
            if len(partes) >= 5 and partes[0] != "id":
                try:
                    falhas = int(partes[4] or 0)
                except ValueError:
                    falhas = 0
                nomes[partes[0]] = {"tipo": partes[1], "nome": partes[2], "link": partes[3], "falhas": falhas}
    return nomes


def salvar_nomes(arq: Path, nomes: dict[str, dict]) -> None:
    linhas = ["id\ttipo\tnome\tlink\tfalhas"]
    for id_ in sorted(nomes):
        n = nomes[id_]
        linhas.append("\t".join([id_, n["tipo"], _limpo(n["nome"]), _limpo(n["link"]), str(n["falhas"])]))
    _salvar_texto(arq, "\n".join(linhas) + "\n")


def resolver_nomes(cli: ClienteML, nomes: dict[str, dict], vistos: dict[str, str]) -> tuple[int, int]:
    """Busca nome e link dos produtos novos. Devolve (achados, ainda pendentes)."""
    pendentes = [
        (i, t)
        for i, t in sorted(vistos.items())
        if i not in nomes or (not nomes[i]["nome"] and nomes[i]["falhas"] < config.TENTATIVAS_NOME)
    ][: config.MAX_NOMES_POR_COLETA]
    achados: dict[str, tuple[str, str]] = {}
    itens = [i for i, t in pendentes if t == "ITEM"]
    outros = [(i, t) for i, t in pendentes if t != "ITEM"]

    def lote(ids):
        st, corpo = cli.get("/items", {"ids": ",".join(ids), "attributes": "id,title,permalink"})
        res = {}
        if st == 200 and isinstance(corpo, list):
            for e in corpo:
                b = e.get("body") if isinstance(e, dict) else None
                if isinstance(e, dict) and e.get("code") == 200 and isinstance(b, dict) and b.get("id") and b.get("title"):
                    res[str(b["id"])] = (b["title"], b.get("permalink") or "")
        return res

    def um(par):
        i, t = par
        caminho = {"PRODUCT": f"/products/{i}", "USER_PRODUCT": f"/user-products/{i}"}.get(t, f"/items/{i}")
        st, corpo = cli.get(caminho)
        if st == 200 and isinstance(corpo, dict):
            nome = corpo.get("name") or corpo.get("title") or ""
            if nome:
                return i, (nome, corpo.get("permalink") or "")
        return i, None

    with ThreadPoolExecutor(config.TRABALHADORES) as ex:
        for res in ex.map(lote, [itens[k : k + 20] for k in range(0, len(itens), 20)]):
            achados.update(res)
        for i, res in ex.map(um, outros):
            if res:
                achados[i] = res

    novos = falhas = 0
    for i, t in pendentes:
        if i in achados:
            nome, link = achados[i]
            nomes[i] = {"tipo": t, "nome": _limpo(nome), "link": _limpo(link), "falhas": 0}
            novos += 1
        else:
            anteriores = nomes.get(i, {}).get("falhas", 0)
            nomes[i] = {"tipo": t, "nome": "", "link": "", "falhas": anteriores + 1}
            falhas += 1
    return novos, falhas


# ---------------------------------------------------------------- buscas em alta


def coletar_tendencias(cli: ClienteML, base: Path, hoje: str, categorias: list[dict]) -> str:
    """Buscas em alta (top 50), 1 vez por semana: geral e por categoria principal."""
    semana = semana_iso(date.fromisoformat(hoje))
    arq = base / "tendencias" / f"{semana}.json"
    if arq.exists():
        return "já coletadas nesta semana"
    alvos = [config.SITE] + [c["id"] for c in categorias if c["nivel"] == 1]

    def uma(gid):
        caminho = f"/trends/{config.SITE}" + ("" if gid == config.SITE else f"/{gid}")
        st, corpo = cli.get(caminho)
        if st == 200 and isinstance(corpo, list):
            lista = [
                {"kw": _limpo(e["keyword"]), "url": _limpo(e.get("url") or "")}
                for e in corpo
                if isinstance(e, dict) and e.get("keyword")
            ]
            return gid, lista, None
        return gid, None, _codigo(st, corpo)

    grupos, erros = {}, {}
    with ThreadPoolExecutor(config.TRABALHADORES) as ex:
        for gid, lista, erro in ex.map(uma, alvos):
            if lista is None:
                erros[gid] = erro
            else:
                grupos[gid] = lista
    if not grupos:
        return f"falhou ({next(iter(erros.values()), 'sem detalhe')}); tento de novo amanhã"
    _salvar_json(arq, {"semana": semana, "data": hoje, "grupos": grupos, "erros": erros})
    return f"ok ({len(grupos)} de {len(alvos)} grupos)"


# ---------------------------------------------------------------- execução


def diagnostico(erros: dict) -> str:
    codigos = list(erros.values())
    if any("PA_UNAUTHORIZED" in c or c.startswith("403") for c in codigos):
        return (
            "O Mercado Livre negou acesso (403). No DevCenter, abra o seu app, vá em Permissões funcionais "
            "e ative a leitura ligada a itens, produtos e categorias. Depois rode de novo."
        )
    if any(c.startswith("401") for c in codigos):
        return "Token recusado (401). Gere outro com ferramentas/primeiro_token.py."
    if any(c.startswith("429") for c in codigos):
        return "Limite de chamadas (429). Diminua CHAMADAS_POR_SEGUNDO em coletor/config.py."
    return f"Exemplo de erro: {codigos[0] if codigos else 'desconhecido'}."


def anotar_coleta(base: Path, linha: dict) -> None:
    base.mkdir(parents=True, exist_ok=True)
    with open(base / "coletas.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(linha, ensure_ascii=False) + "\n")


def _mascarar(*valores) -> None:
    """No GitHub Actions, esconde os tokens de qualquer log."""
    if os.environ.get("GITHUB_ACTIONS") == "true":
        for v in valores:
            if v:
                print(f"::add-mask::{v}", flush=True)


def _refresh_token(raiz: Path) -> str:
    valor = os.environ.get("ML_REFRESH_TOKEN", "").strip()
    if valor:
        return valor
    arq = raiz / ".refresh_token"
    return arq.read_text("utf-8").strip() if arq.exists() else ""


def _guardar_refresh_token(raiz: Path, novo: str) -> None:
    destino = os.environ.get("NOVO_TOKEN_ARQUIVO", "").strip()
    if destino:
        Path(destino).write_text(novo, encoding="utf-8")
        return
    (raiz / ".refresh_token").write_text(novo, encoding="utf-8")
    print(
        "Aviso: rodando fora do GitHub. O novo refresh token ficou em .refresh_token e o do segredo do "
        "GitHub deixou de valer. Para voltar ao GitHub, rode ferramentas/primeiro_token.py de novo."
    )


def main(argv=None, sessao=None) -> int:
    p = argparse.ArgumentParser(description="Coleta diária dos mais vendidos do Mercado Livre.")
    p.add_argument("--dados", default="dados", help="pasta de dados (padrão: dados)")
    p.add_argument("--data", default=None, help="data da coleta AAAA-MM-DD (padrão: hoje em Brasília)")
    p.add_argument("--ritmo", type=float, default=None, help="chamadas por segundo (0 = sem pausa)")
    a = p.parse_args(argv)

    base = Path(a.dados)
    raiz = base.resolve().parent
    hoje = a.data or hoje_sp()
    inicio = time.monotonic()

    client_id = os.environ.get("ML_CLIENT_ID", "").strip()
    client_secret = os.environ.get("ML_CLIENT_SECRET", "").strip()
    refresh = _refresh_token(raiz)
    if not (client_id and client_secret and refresh):
        print("ERRO: faltam ML_CLIENT_ID, ML_CLIENT_SECRET ou ML_REFRESH_TOKEN. Veja o passo 4 do README.")
        return 1
    try:
        token = renovar_token(client_id, client_secret, refresh, sessao=sessao)
    except ErroToken as e:
        print(f"ERRO: {e}")
        print(
            "O refresh token vale 6 meses e só pode ser usado uma vez. Rode ferramentas/primeiro_token.py "
            "no seu PC para gerar outro e atualize o segredo ML_REFRESH_TOKEN no GitHub."
        )
        anotar_coleta(base, {"data": hoje, "ok": 0, "erro": "o Mercado Livre recusou o token; refaça o passo 3 do README"})
        return 1
    _mascarar(token["access_token"], token["refresh_token"])
    _guardar_refresh_token(raiz, token["refresh_token"])

    cli = ClienteML(
        token["access_token"],
        sessao=sessao,
        por_segundo=a.ritmo,
        espera_base=0 if a.ritmo == 0 else 1.0,
    )

    try:
        categorias = carregar_categorias(cli, base, hoje)
    except ErroColeta as e:
        print(f"ERRO: {e}")
        anotar_coleta(base, {"data": hoje, "ok": 0, "erro": str(e)})
        return 2

    ranking, erros, vazias = coletar_mais_vendidos(cli, categorias)
    linha = {"data": hoje, "categorias": len(categorias), "ok": len(ranking), "sem_ranking": vazias, "erros": len(erros)}
    if erros:
        linha["exemplos_erro"] = dict(list(erros.items())[:5])
    if not ranking:
        motivo = diagnostico(erros)
        print("ERRO: nenhuma categoria respondeu. " + motivo)
        linha["erro"] = motivo
        anotar_coleta(base, linha)
        return 2

    _salvar_gz(base / "historico" / hoje[:4] / f"{hoje}.json.gz", {"data": hoje, "rank": ranking, "erros": erros})

    vistos = {id_: tipo_por_id(id_, tipo) for itens in ranking.values() for _, id_, tipo in itens}
    nomes = ler_nomes(base / "nomes.tsv")
    novos, pendentes = resolver_nomes(cli, nomes, vistos)
    salvar_nomes(base / "nomes.tsv", nomes)
    linha.update({"nomes_novos": novos, "nomes_pendentes": pendentes})

    linha["tendencias"] = coletar_tendencias(cli, base, hoje, categorias)
    linha["chamadas"] = cli.chamadas
    linha["duracao_s"] = round(time.monotonic() - inicio, 1)
    anotar_coleta(base, linha)

    print(
        f"Coleta {hoje}: {len(ranking)} categorias com ranking ({vazias} sem ranking publicado), "
        f"{len(erros)} com erro; {novos} nomes novos, {pendentes} pendentes; "
        f"buscas em alta: {linha['tendencias']}; {cli.chamadas} chamadas em {linha['duracao_s']} s."
    )
    if len(erros) > 0.2 * len(categorias):
        print("Aviso: mais de 20% das categorias falharam. " + diagnostico(erros))
    return 0


if __name__ == "__main__":
    sys.exit(main())
