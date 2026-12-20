"""Testa coleta e painel com a API simulada (dados fictícios).

Rode na raiz do projeto:  python -m testes.teste_pipeline
"""

from __future__ import annotations

import contextlib
import gzip
import io
import json
import os
import tempfile
from datetime import date, timedelta
from pathlib import Path

from coletor import agregar, coletar
from coletor.agregar import forca
from testes.simulador import SessaoSimulada


def rodar_dias(base: Path, sim: SessaoSimulada, inicio: date, dias: int) -> None:
    arq_token = base.parent / "novo_token"
    os.environ.update({"ML_CLIENT_ID": "sim", "ML_CLIENT_SECRET": "sim", "NOVO_TOKEN_ARQUIVO": str(arq_token)})
    for k in range(dias):
        d = (inicio + timedelta(days=k)).isoformat()
        sim.hoje = d
        os.environ["ML_REFRESH_TOKEN"] = sim.refresh_atual
        with contextlib.redirect_stdout(io.StringIO()):
            rc = coletar.main(["--dados", str(base), "--data", d, "--ritmo", "0"], sessao=sim)
        assert rc == 0, f"coleta de {d} terminou com código {rc}"
        assert arq_token.read_text() == sim.refresh_atual, "o novo refresh token não foi guardado"


def ler_dia(arq: Path) -> dict:
    with gzip.open(arq, "rt", encoding="utf-8") as f:
        return json.load(f)


def conferir_janela(base: Path, site: Path, cid: str, k: int) -> None:
    """Recalcula a força do período direto dos arquivos brutos e compara com o painel."""
    dias = [ler_dia(a) for a in sorted(base.glob("historico/*/*.json.gz"), key=lambda a: a.name)]
    dias = [d for d in dias if cid in d["rank"]]
    atual, anterior = dias[-k:], dias[-2 * k : -k]
    def medias(lista):
        soma: dict[str, float] = {}
        for d in lista:
            for pos, id_, _ in d["rank"][cid]:
                soma[id_] = soma.get(id_, 0) + forca(pos)
        return {i: v / len(lista) for i, v in soma.items()}
    fa, fp = medias(atual), medias(anterior)
    painel = json.loads((site / "dados" / "cat" / f"{cid}.json").read_text("utf-8"))
    j = painel["janelas"][str(k)]
    esperado_top = sorted(fa.items(), key=lambda x: -x[1])[:10]
    assert [round(v, 1) for _, v in esperado_top] == [x[1] for x in j["top"]], f"top {k} dias de {cid} não confere"
    for id_, delta, _, agora, antes in j.get("sobe", []) + j.get("cai", []):
        assert abs((fa.get(id_, 0) - fp.get(id_, 0)) - delta) < 0.06, f"variação de {id_} não confere"
        assert abs(fa.get(id_, 0) - agora) < 0.06 and abs(fp.get(id_, 0) - antes) < 0.06


def teste_completo() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp) / "dados"
        site = Path(tmp) / "_site"
        sim = SessaoSimulada()
        rodar_dias(base, sim, date(2026, 9, 1), 110)

        dias = sorted(base.glob("historico/*/*.json.gz"))
        assert len(dias) == 110, len(dias)
        linhas = (base / "coletas.jsonl").read_text("utf-8").splitlines()
        assert len(linhas) == 110
        nomes = coletar.ler_nomes(base / "nomes.tsv")
        vistos = {id_ for a in dias for itens in ler_dia(a)["rank"].values() for _, id_, _ in itens}
        sem_nome = [i for i in vistos if not nomes.get(i, {}).get("nome")]
        assert not sem_nome, f"{len(sem_nome)} produtos ficaram sem nome"
        semanas = list((base / "tendencias").glob("*.json"))
        assert 15 <= len(semanas) <= 17, len(semanas)

        with contextlib.redirect_stdout(io.StringIO()):
            agregar.main(["--dados", str(base), "--saida", str(site), "--docs", str(Path(__file__).parents[1] / "docs")])
        indice = json.loads((site / "dados" / "indice.json").read_text("utf-8"))
        assert indice["dias_coletados"] == 110
        assert all(c["tem"] for c in indice["categorias"]), "categoria sem dados"
        assert (site / "index.html").exists(), "o painel não foi copiado"
        for cid in ("MLB9201", "MLB9100", "MLB9601"):
            for k in (7, 30, 90):
                conferir_janela(base, site, cid, k)
        cat = json.loads((site / "dados" / "cat" / "MLB9201.json").read_text("utf-8"))
        assert len(cat["datas"]) == 90
        assert all(len(v["p"]) in (0, 90) for v in cat["itens"].values())
        assert cat["mensal"]["meses"][0] == "2026-09" and cat["mensal"]["meses"][-1] == "2026-12"
        tend = json.loads((site / "dados" / "tend" / "MLB.json").read_text("utf-8"))
        assert tend["semanas"] and tend["kw"]
        resumo = json.loads((site / "dados" / "resumo.json").read_text("utf-8"))
        assert resumo["altas"], "resumo sem maiores altas"
        print("ok  coleta de 110 dias, nomes, buscas em alta e números do painel conferidos")


def teste_poucos_dias() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp) / "dados"
        site = Path(tmp) / "_site"
        rodar_dias(base, SessaoSimulada(), date(2026, 12, 1), 5)
        with contextlib.redirect_stdout(io.StringIO()):
            agregar.main(["--dados", str(base), "--saida", str(site), "--docs", "nao-existe"])
        cat = json.loads((site / "dados" / "cat" / "MLB9201.json").read_text("utf-8"))
        j7 = cat["janelas"]["7"]
        assert j7["dias"] == 5 and j7["dias_ant"] == 0 and "sobe" not in j7
        assert cat["janelas"]["30"]["dias"] == 5
        print("ok  com 5 dias, o painel marca período parcial e não inventa comparação")


def teste_token_recusado() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp) / "dados"
        sim = SessaoSimulada()
        os.environ.update({"ML_CLIENT_ID": "sim", "ML_CLIENT_SECRET": "sim", "ML_REFRESH_TOKEN": "TG-velho",
                           "NOVO_TOKEN_ARQUIVO": str(Path(tmp) / "novo")})
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            rc = coletar.main(["--dados", str(base), "--data", "2026-12-01", "--ritmo", "0"], sessao=sim)
        assert rc == 1 and "primeiro_token" in saida.getvalue()
        assert not base.exists() or not list(base.glob("historico/*/*"))
        print("ok  refresh token recusado: para sem gravar nada e explica como refazer")


def teste_sem_permissao() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp) / "dados"
        sim = SessaoSimulada()
        sim.negar_ranking = True
        sim.hoje = "2026-12-01"
        os.environ.update({"ML_CLIENT_ID": "sim", "ML_CLIENT_SECRET": "sim", "ML_REFRESH_TOKEN": sim.refresh_atual,
                           "NOVO_TOKEN_ARQUIVO": str(Path(tmp) / "novo")})
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            rc = coletar.main(["--dados", str(base), "--data", "2026-12-01", "--ritmo", "0"], sessao=sim)
        assert rc == 2 and "Permissões funcionais" in saida.getvalue()
        assert (Path(tmp) / "novo").read_text() == sim.refresh_atual, "token novo perdido mesmo com a coleta falhando"
        assert not list(base.glob("historico/*/*"))
        print("ok  sem permissão no app: falha com instrução clara e o token novo continua guardado")


if __name__ == "__main__":
    teste_completo()
    teste_poucos_dias()
    teste_token_recusado()
    teste_sem_permissao()
    print("Todos os testes passaram.")
