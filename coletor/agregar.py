"""Monta o painel a partir de dados/.

Copia docs/ para a pasta de saída (padrão _site/) e grava em _site/dados/:
- indice.json       categorias, datas e situação das últimas coletas
- resumo.json       maiores altas da semana em todas as categorias
- cat/<id>.json     por categoria: posição diária, períodos 7/30/90 dias e sazonalidade mensal
- tend/<grupo>.json buscas em alta: semanas recentes e sazonalidade mensal

Força no ranking (0 a 100): 1º lugar = 100, 20º = 5, fora do top 20 = 0, em média nos dias do período.
É uma medida de posição relativa, não de unidades vendidas.
"""

from __future__ import annotations

import argparse
import gzip
import json
import shutil
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from . import config
from .coletar import ler_nomes


def forca(pos) -> int:
    return max(0, 21 - pos) * 5 if isinstance(pos, int) and pos >= 1 else 0


def media(posicoes: dict, datas: list[str]) -> float:
    return sum(forca(posicoes.get(d)) for d in datas) / len(datas) if datas else 0.0


def _gravar(arq: Path, dados) -> None:
    arq.parent.mkdir(parents=True, exist_ok=True)
    arq.write_text(json.dumps(dados, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def janela(pos_ids: dict, datas_c: list[str], k: int) -> dict:
    """Compara os últimos k dias coletados com os k anteriores."""
    atual = datas_c[-k:]
    anterior = datas_c[-2 * k : -k] if len(datas_c) > k else []
    ultima = datas_c[-1] if datas_c else None
    linhas = []
    for id_, posicoes in pos_ids.items():
        fa = media(posicoes, atual)
        fp = media(posicoes, anterior) if anterior else None
        if fa == 0 and not fp:
            continue
        linhas.append((id_, fa, fp, posicoes.get(ultima), sum(1 for d in atual if d in posicoes)))

    top = sorted((x for x in linhas if x[1] > 0), key=lambda x: (-x[1], x[3] or 99, x[0]))[: config.TOP_LISTA]
    res = {"dias": len(atual), "dias_ant": len(anterior), "top": [[x[0], round(x[1], 1), x[3], x[4]] for x in top]}
    if anterior:
        deltas = [(x[0], x[1] - x[2], x[2], x[1]) for x in linhas]
        sobe = sorted((d for d in deltas if d[1] >= 0.05), key=lambda d: (-d[1], d[0]))[: config.TOP_MOVIMENTO]
        cai = sorted((d for d in deltas if d[1] <= -0.05), key=lambda d: (d[1], d[0]))[: config.TOP_MOVIMENTO]
        # [id, variação, entrou/saiu do top 20, força agora, força antes]
        res["sobe"] = [[d[0], round(d[1], 1), d[2] == 0, round(d[3], 1), round(d[2], 1)] for d in sobe]
        res["cai"] = [[d[0], round(d[1], 1), d[3] == 0, round(d[3], 1), round(d[2], 1)] for d in cai]
    return res


def _info(id_: str, nomes: dict, tipos: dict) -> dict:
    n = nomes.get(id_, {})
    return {"n": n.get("nome") or "", "l": n.get("link") or "", "t": tipos.get(id_) or n.get("tipo") or ""}


def agregar_produtos(base: Path, saida: Path, categorias: list[dict], nomes: dict) -> tuple[list[str], dict, dict]:
    arquivos = sorted(base.glob("historico/*/*.json.gz"), key=lambda a: a.name)
    guardar = max(config.DIAS_PAINEL, 2 * max(config.JANELAS))
    corte = len(arquivos) - guardar

    datas_cat: dict[str, list[str]] = defaultdict(list)
    pos_cat: dict[str, dict[str, dict[str, int]]] = defaultdict(lambda: defaultdict(dict))
    tipos: dict[str, str] = {}
    soma_mes: dict[str, dict[str, dict[str, float]]] = defaultdict(lambda: defaultdict(lambda: defaultdict(float)))
    dias_mes: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    datas: list[str] = []

    for k, arq in enumerate(arquivos):
        with gzip.open(arq, "rt", encoding="utf-8") as f:
            dia = json.load(f)
        d = dia["data"]
        mes = d[:7]
        datas.append(d)
        for cid, itens in (dia.get("rank") or {}).items():
            dias_mes[cid][mes] += 1
            if k >= corte:
                datas_cat[cid].append(d)
            for pos, id_, tipo in itens:
                if tipo:
                    tipos[id_] = tipo
                f_ = forca(pos)
                if f_:
                    soma_mes[cid][id_][mes] += f_
                if k >= corte:
                    pos_cat[cid][id_][d] = pos

    janelas_por_cat = {}
    for c in categorias:
        cid = c["id"]
        dc = datas_cat.get(cid, [])
        if not dc and cid not in dias_mes:
            continue
        pos_ids = pos_cat.get(cid, {})
        js = {k: janela(pos_ids, dc, k) for k in config.JANELAS}
        janelas_por_cat[cid] = js
        painel = dc[-config.DIAS_PAINEL :]

        itens = {}
        for j in js.values():
            for chave in ("top", "sobe", "cai"):
                for linha in j.get(chave, []):
                    id_ = linha[0]
                    if id_ not in itens:
                        posicoes = pos_ids.get(id_, {})
                        itens[id_] = {**_info(id_, nomes, tipos), "p": [posicoes.get(d) for d in painel]}

        sazonal = {}
        meses = sorted(dias_mes.get(cid, {}))
        if meses:
            series = {
                id_: [round(por_mes.get(m, 0) / dias_mes[cid][m], 1) for m in meses]
                for id_, por_mes in soma_mes.get(cid, {}).items()
            }
            # os que mais variam ao longo dos meses primeiro (é isso que mostra a época de cada um)
            fortes = [i for i in series if max(series[i]) >= 20] or list(series)
            escolhidos = sorted(fortes, key=lambda i: (-(max(series[i]) - min(series[i])), -sum(series[i]), i))
            escolhidos = escolhidos[: config.MAX_ITENS_SAZONAL]
            sazonal = {"meses": meses, "itens": {i: series[i] for i in escolhidos}}
            for i in escolhidos:
                itens.setdefault(i, {**_info(i, nomes, tipos), "p": []})

        _gravar(
            saida / "cat" / f"{cid}.json",
            {
                "id": cid,
                "dias_coletados": sum(dias_mes.get(cid, {}).values()),
                "datas": painel,
                "itens": itens,
                "janelas": {str(k): v for k, v in js.items()},
                "mensal": sazonal,
            },
        )
    return datas, janelas_por_cat, tipos


def agregar_tendencias(base: Path, saida: Path) -> list[str]:
    arquivos = sorted((base / "tendencias").glob("*.json"))
    semanas: list[tuple[str, str]] = []
    por_grupo: dict[str, dict[str, list[str]]] = defaultdict(dict)
    urls: dict[str, dict[str, str]] = defaultdict(dict)
    for arq in arquivos:
        t = json.loads(arq.read_text("utf-8"))
        semanas.append((t["semana"], t.get("data") or ""))
        for gid, lista in (t.get("grupos") or {}).items():
            por_grupo[gid][t["semana"]] = [e["kw"] for e in lista]
            for e in lista:
                if e.get("url"):
                    urls[gid][e["kw"]] = e["url"]

    recentes = [s for s, _ in semanas][-config.SEMANAS_TENDENCIAS :]
    data_da_semana = dict(semanas)
    mes_da_semana = {s: d[:7] for s, d in semanas}
    for gid, por_sem in por_grupo.items():
        # posição na lista da semana: 1-10 cresceram mais, 11-30 mais procuradas, 31-50 populares
        ranks: dict[str, list] = {}
        for k, s in enumerate(recentes):
            for r, kw in enumerate(por_sem.get(s, []), 1):
                ranks.setdefault(kw, [None] * len(recentes))[k] = r
        # sazonalidade: em quantas semanas do mês a busca esteve na lista (%)
        presenca: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
        n_sem: dict[str, int] = defaultdict(int)
        for s, lista in por_sem.items():
            m = mes_da_semana.get(s, "")
            n_sem[m] += 1
            for kw in set(lista):
                presenca[kw][m] += 1
        meses = sorted(n_sem)
        series = {kw: [round(100 * v.get(m, 0) / n_sem[m]) for m in meses] for kw, v in presenca.items()}
        top = sorted(series, key=lambda kw: (-(max(series[kw]) - min(series[kw])), -sum(series[kw]), kw))
        top = top[: config.MAX_BUSCAS_SAZONAL]
        _gravar(
            saida / "tend" / f"{gid}.json",
            {
                "id": gid,
                "semanas": recentes,
                "datas": [data_da_semana.get(s, "") for s in recentes],
                "kw": ranks,
                "url": {kw: urls[gid][kw] for kw in ranks if kw in urls[gid]},
                "mensal": {"meses": meses, "kw": {kw: series[kw] for kw in top}},
            },
        )
    return sorted(por_grupo)


def _coletas(base: Path) -> list[dict]:
    arq = base / "coletas.jsonl"
    if not arq.exists():
        return []
    por_data = {}
    for linha in arq.read_text("utf-8").splitlines():
        try:
            c = json.loads(linha)
        except ValueError:
            continue
        if c.get("data"):
            por_data[c["data"]] = c
    campos = ("data", "categorias", "ok", "sem_ranking", "erros", "tendencias", "erro")
    return [{k: por_data[d][k] for k in campos if k in por_data[d]} for d in sorted(por_data)][-14:]


def agregar(base: Path, saida: Path, docs: Path | None = None, demo: bool = False) -> dict:
    if saida.exists():
        shutil.rmtree(saida)
    if docs and docs.exists():
        shutil.copytree(docs, saida, ignore=shutil.ignore_patterns("dados"))
    destino = saida / "dados"
    destino.mkdir(parents=True, exist_ok=True)

    arq_cat = base / "categorias.json"
    categorias = json.loads(arq_cat.read_text("utf-8"))["categorias"] if arq_cat.exists() else []
    nomes = ler_nomes(base / "nomes.tsv")
    datas, janelas_por_cat, tipos = agregar_produtos(base, destino, categorias, nomes)
    grupos = agregar_tendencias(base, destino)

    altas, vistos = [], set()
    candidatos = [
        (linha[1], linha[0], cid, linha[2], linha[3], linha[4])
        for cid, js in janelas_por_cat.items()
        for linha in js[7].get("sobe", [])
    ]
    for delta, id_, cid, novo, agora, antes in sorted(candidatos, key=lambda x: (-x[0], x[1])):
        if id_ not in vistos:
            vistos.add(id_)
            altas.append(
                {"id": id_, **_info(id_, nomes, tipos), "cat": cid, "d": delta, "novo": novo, "agora": agora, "antes": antes}
            )
        if len(altas) >= 15:
            break
    _gravar(destino / "resumo.json", {"ultima_data": datas[-1] if datas else None, "altas": altas})

    indice = {
        "gerado_em": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "demo": demo,
        "primeira_data": datas[0] if datas else None,
        "ultima_data": datas[-1] if datas else None,
        "dias_coletados": len(datas),
        "categorias": [
            {"id": c["id"], "nome": c["nome"], "nivel": c["nivel"], "pai": c["pai"], "tem": c["id"] in janelas_por_cat}
            for c in categorias
        ],
        "grupos_buscas": grupos,
        "coletas": _coletas(base),
    }
    _gravar(destino / "indice.json", indice)
    return indice


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Monta o painel do Radar ML a partir de dados/.")
    p.add_argument("--dados", default="dados")
    p.add_argument("--saida", default="_site")
    p.add_argument("--docs", default="docs")
    p.add_argument("--demo", action="store_true", help="marca o painel como dados fictícios")
    a = p.parse_args(argv)
    indice = agregar(Path(a.dados), Path(a.saida), Path(a.docs), demo=a.demo)
    com_dados = sum(1 for c in indice["categorias"] if c["tem"])
    print(
        f"Painel montado em {a.saida}: {indice['dias_coletados']} dias de coleta, "
        f"{com_dados} de {len(indice['categorias'])} categorias com dados, "
        f"{len(indice['grupos_buscas'])} grupos de buscas em alta."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
