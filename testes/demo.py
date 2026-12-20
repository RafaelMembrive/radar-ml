"""Gera uma prévia do painel com DADOS FICTÍCIOS (1 ano simulado), sem precisar do Mercado Livre.

Rode na raiz do projeto:
    python -m testes.demo
    python -m http.server 8000 --directory _demo
e abra http://localhost:8000 no navegador.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import tempfile
from datetime import date, timedelta
from pathlib import Path

from coletor import agregar
from testes.simulador import SessaoSimulada
from testes.teste_pipeline import rodar_dias


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Prévia do painel com dados fictícios.")
    p.add_argument("--saida", default="_demo")
    p.add_argument("--dias", type=int, default=400)
    p.add_argument("--ate", default=None, help="último dia simulado (AAAA-MM-DD); padrão: ontem")
    a = p.parse_args(argv)
    fim = date.fromisoformat(a.ate) if a.ate else date.today() - timedelta(days=1)
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp) / "dados"
        rodar_dias(base, SessaoSimulada(), fim - timedelta(days=a.dias - 1), a.dias)
        with contextlib.redirect_stdout(io.StringIO()):
            agregar.agregar(base, Path(a.saida), Path(__file__).parents[1] / "docs", demo=True)
    print(f"Prévia com dados fictícios em {a.saida}/. Abra com: python -m http.server 8000 --directory {a.saida}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
