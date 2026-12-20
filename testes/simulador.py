"""API do Mercado Livre de mentira, para testar o coletor e gerar a prévia do painel.

TUDO AQUI É FICTÍCIO: categorias, produtos, posições e buscas são inventados por fórmulas
de sazonalidade. Serve só para conferir se o código funciona e como o painel fica.
"""

from __future__ import annotations

import json
import math
import random
import threading
from datetime import date
from urllib.parse import parse_qs, urlparse

# centro (dia do ano) e largura (dias) de cada perfil de sazonalidade
PERFIS = {
    "estavel": None,
    "verao": (15, 40),
    "inverno": (182, 30),
    "natal": (349, 12),
    "criancas": (281, 8),
    "maes": (126, 8),
    "pais": (218, 8),
    "aulas": (28, 14),
    "carnaval": (41, 7),
    "pascoa": (90, 9),
    "seco": (232, 25),
    "primavera": (273, 25),
}

CATEGORIAS = [
    ("MLB9100", "Casa e Decoração", [
        ("MLB9101", "Iluminação", [
            ("Fita LED para sala", "estavel"), ("Luminária de mesa articulada", "aulas"),
            ("Pisca-pisca 100 LEDs", "natal"), ("Lâmpada LED inteligente", "estavel"),
            ("Refletor solar para jardim", "verao"), ("Abajur de cabeceira", "maes"),
            ("Arandela de parede", "estavel"), ("Luminária de emergência", "verao")]),
        ("MLB9102", "Cama, mesa e banho", [
            ("Cobertor de microfibra casal", "inverno"), ("Edredom dupla face", "inverno"),
            ("Jogo de lençol 400 fios", "estavel"), ("Toalha de banho gigante", "verao"),
            ("Manta para sofá", "inverno"), ("Travesseiro de fibra", "estavel"),
            ("Toalha de mesa natalina", "natal"), ("Kit toalhas para presente", "maes")]),
        ("MLB9103", "Organização", [
            ("Organizador de gavetas", "estavel"), ("Caixa organizadora 30 L", "estavel"),
            ("Sapateira vertical", "estavel"), ("Cabideiro de chão", "estavel"),
            ("Etiquetas escolares", "aulas"), ("Porta-temperos giratório", "maes"),
            ("Nicho de parede", "estavel"), ("Mochila escolar", "aulas")]),
    ]),
    ("MLB9200", "Eletrodomésticos", [
        ("MLB9201", "Climatização", [
            ("Ventilador de coluna", "verao"), ("Ventilador de mesa", "verao"),
            ("Climatizador evaporativo", "verao"), ("Aquecedor elétrico portátil", "inverno"),
            ("Umidificador de ar", "seco"), ("Ar-condicionado portátil", "verao"),
            ("Aquecedor a óleo", "inverno"), ("Desumidificador", "estavel")]),
        ("MLB9202", "Cozinha", [
            ("Air fryer 4 L", "estavel"), ("Panela elétrica de arroz", "estavel"),
            ("Chocolateira elétrica", "inverno"), ("Sorveteira", "verao"),
            ("Forma de ovo de Páscoa", "pascoa"), ("Cafeteira", "pais"),
            ("Kit churrasco", "pais"), ("Liquidificador", "estavel")]),
    ]),
    ("MLB9300", "Brinquedos", [
        ("MLB9301", "Bonecos e bonecas", [
            ("Boneca bebê", "criancas"), ("Boneco articulado", "criancas"),
            ("Casinha de bonecas", "natal"), ("Pelúcia urso", "maes"),
            ("Boneco de vinil", "estavel"), ("Kit médico infantil", "criancas"),
            ("Carrinho de boneca", "natal"), ("Fantoche de mão", "estavel")]),
        ("MLB9302", "Piscina e praia", [
            ("Piscina inflável 1000 L", "verao"), ("Boia infantil", "verao"),
            ("Pistola de água", "carnaval"), ("Kit praia baldinho", "verao"),
            ("Óculos de natação infantil", "verao"), ("Colete salva-vidas", "verao"),
            ("Prancha de bodyboard", "verao"), ("Bola de praia", "estavel")]),
    ]),
    ("MLB9400", "Esportes e Lazer", [
        ("MLB9401", "Camping", [
            ("Barraca para 4 pessoas", "carnaval"), ("Cooler 30 L", "verao"),
            ("Saco de dormir", "inverno"), ("Lanterna de cabeça", "estavel"),
            ("Cadeira de praia", "verao"), ("Fogareiro portátil", "inverno"),
            ("Colchão inflável", "estavel"), ("Garrafa térmica", "inverno")]),
        ("MLB9402", "Ciclismo", [
            ("Capacete de ciclismo", "estavel"), ("Bicicleta aro 29", "natal"),
            ("Luz de bike recarregável", "estavel"), ("Bomba de ar portátil", "estavel"),
            ("Bermuda de ciclismo", "verao"), ("Suporte de celular para bike", "estavel"),
            ("Cadeado de bike", "estavel"), ("Luvas de ciclismo", "inverno")]),
    ]),
    ("MLB9500", "Ferramentas e Jardim", [
        ("MLB9501", "Ferramentas elétricas", [
            ("Furadeira de impacto", "pais"), ("Parafusadeira 12 V", "pais"),
            ("Lixadeira orbital", "estavel"), ("Kit de brocas", "estavel"),
            ("Serra tico-tico", "estavel"), ("Esmerilhadeira", "estavel"),
            ("Tupia manual", "pais"), ("Soprador térmico", "estavel")]),
        ("MLB9502", "Jardinagem", [
            ("Mangueira 30 m", "verao"), ("Cortador de grama elétrico", "verao"),
            ("Kit jardinagem", "maes"), ("Vaso autoirrigável", "estavel"),
            ("Adubo orgânico", "primavera"), ("Pulverizador manual", "primavera"),
            ("Sementes de hortaliças", "primavera"), ("Tesoura de poda", "estavel")]),
    ]),
    ("MLB9600", "Festas e Datas", [
        ("MLB9601", "Natal", [
            ("Árvore de Natal 1,80 m", "natal"), ("Kit enfeites de Natal", "natal"),
            ("Presépio", "natal"), ("Gorro de Papai Noel", "natal"),
            ("Guirlanda de porta", "natal"), ("Bolas de Natal", "natal"),
            ("Saco de presente", "natal"), ("Estrela de árvore", "natal")]),
        ("MLB9602", "Carnaval", [
            ("Fantasia adulto", "carnaval"), ("Glitter biodegradável", "carnaval"),
            ("Tiara de carnaval", "carnaval"), ("Leque de festa", "carnaval"),
            ("Confete e serpentina", "carnaval"), ("Colar havaiano", "carnaval"),
            ("Óculos de festa", "estavel"), ("Balões metalizados", "estavel")]),
    ]),
]

VARIANTES = [("", 1.0), (" premium", 0.55), (" compacto", 0.8), (" kit 2 unidades", 0.45)]
TIPOS = ["PRODUCT", "ITEM", "PRODUCT", "USER_PRODUCT"]


def _sazonal(perfil: str, dia_do_ano: int) -> float:
    p = PERFIS.get(perfil)
    if not p:
        return 0.0
    centro, largura = p
    dist = abs(dia_do_ano - centro)
    dist = min(dist, 365 - dist)
    return math.exp(-0.5 * (dist / largura) ** 2)


class Resposta:
    def __init__(self, status: int, corpo):
        self.status_code = status
        self._corpo = corpo
        self.headers = {}

    def json(self):
        if self._corpo is None:
            raise ValueError("sem corpo")
        return json.loads(json.dumps(self._corpo))


class SessaoSimulada:
    """Faz o papel de requests.Session diante do coletor."""

    def __init__(self, semente: int = 7, falhas: bool = True):
        self.headers: dict = {}
        self.hoje = "2026-01-01"
        self.refresh_atual = "TG-simulado-0"
        self.emissoes = 0
        self.falhas = falhas
        self.negar_ranking = False  # simula app sem permissão funcional
        self._trava = threading.Lock()
        self._pedidos_nome: dict[str, int] = {}
        rnd = random.Random(semente)
        self.produtos: dict[str, dict] = {}
        self.folha_de: dict[str, list[str]] = {}
        self.filhos: dict[str, list[tuple[str, str]]] = {}
        self.nomes_cat: dict[str, str] = {}
        n = 0
        for pid, pnome, folhas in CATEGORIAS:
            self.nomes_cat[pid] = pnome
            self.filhos[pid] = [(fid, fnome) for fid, fnome, _ in folhas]
            for fid, fnome, tipos in folhas:
                self.nomes_cat[fid] = fnome
                ids = []
                for tipo_nome, perfil in tipos:
                    sazonal = perfil != "estavel"
                    base = rnd.uniform(8, 30) if sazonal else rnd.uniform(35, 90)
                    amp = rnd.uniform(5, 11) if sazonal else 0.0
                    for sufixo, mult in VARIANTES:
                        n += 1
                        t = TIPOS[n % 4]
                        prefixo = {"PRODUCT": "MLB9P", "ITEM": "MLB9I", "USER_PRODUCT": "MLBU9"}[t]
                        id_ = f"{prefixo}{n:05d}"
                        self.produtos[id_] = {
                            "nome": f"{tipo_nome}{sufixo}", "tipo": t, "perfil": perfil, "base": base * mult,
                            "amp": amp, "fases": [rnd.uniform(0, 6.283) for _ in range(3)], "folha": fid, "pai": pid,
                            "termo": tipo_nome.lower(),
                        }
                        ids.append(id_)
                self.folha_de[fid] = ids
                self.folha_de.setdefault(pid, []).extend(ids)

    # ---------------------------------------------------------- modelo

    def _demanda(self, id_: str, dia: date) -> float:
        p = self.produtos[id_]
        t = dia.toordinal()
        onda = sum(0.22 * math.sin(t / per + f) for per, f in zip((9.0, 23.0, 61.0), p["fases"]))
        ruido = random.Random(f"{id_}|{t}").lognormvariate(0, 0.10)
        return p["base"] * (1 + p["amp"] * _sazonal(p["perfil"], dia.timetuple().tm_yday)) * math.exp(onda) * ruido

    def _ranking(self, cid: str) -> list[str]:
        dia = date.fromisoformat(self.hoje)
        ids = self.folha_de.get(cid, [])
        return sorted(ids, key=lambda i: -self._demanda(i, dia))[:20]

    def _interesse(self, gid: str, dia: date) -> dict[str, float]:
        ids = list(self.produtos) if gid == "MLB" else self.folha_de.get(gid, [])
        interesse: dict[str, float] = {}
        for i in ids:
            p = self.produtos[i]
            interesse[p["termo"]] = interesse.get(p["termo"], 0.0) + self._demanda(i, dia)
        return interesse

    def _buscas(self, gid: str) -> list[str]:
        """Imita a lista real: 10 que mais cresceram, 20 mais procuradas, 20 populares da semana."""
        dia = date.fromisoformat(self.hoje)
        agora = self._interesse(gid, dia)
        semana = self._interesse(gid, date.fromordinal(dia.toordinal() - 7))
        quinzena = self._interesse(gid, date.fromordinal(dia.toordinal() - 14))
        n = len(agora)
        a, b, c = (10, 20, 20) if n >= 80 else (max(2, n // 8), max(3, n // 5), max(2, n // 8))
        cresce = sorted(agora, key=lambda k: -agora[k] / semana[k])[:a]
        resto = [k for k in agora if k not in cresce]
        procuradas = sorted(resto, key=lambda k: -agora[k])[:b]
        resto = [k for k in resto if k not in procuradas]
        populares = sorted(resto, key=lambda k: -agora[k] / quinzena[k])[:c]
        return cresce + procuradas + populares

    # ---------------------------------------------------------- HTTP

    def post(self, url, data=None, headers=None, timeout=None):
        with self._trava:
            if urlparse(url).path != "/oauth/token" or (data or {}).get("refresh_token") != self.refresh_atual:
                return Resposta(400, {"error": "invalid_grant", "message": "invalid refresh token"})
            self.emissoes += 1
            self.refresh_atual = f"TG-simulado-{self.emissoes}"
            return Resposta(200, {
                "access_token": f"APP_USR-simulado-{self.emissoes}", "token_type": "Bearer", "expires_in": 21600,
                "scope": "offline_access read", "user_id": 1, "refresh_token": self.refresh_atual,
            })

    def get(self, url, params=None, timeout=None):
        caminho = urlparse(url).path
        partes = [p for p in caminho.split("/") if p]
        params = dict(params or {})
        if "?" in url:
            params.update({k: v[0] for k, v in parse_qs(urlparse(url).query).items()})
        dia = date.fromisoformat(self.hoje)

        if partes == ["sites", "MLB", "categories"]:
            return Resposta(200, [{"id": pid, "name": nome} for pid, nome, _ in CATEGORIAS])
        if len(partes) == 2 and partes[0] == "categories" and partes[1] in self.nomes_cat:
            cid = partes[1]
            filhos = [{"id": f, "name": n, "total_items_in_this_category": 1000} for f, n in self.filhos.get(cid, [])]
            return Resposta(200, {"id": cid, "name": self.nomes_cat[cid], "children_categories": filhos})
        if len(partes) == 4 and partes[0] == "highlights":
            cid = partes[3]
            if self.negar_ranking:
                return Resposta(403, {"code": "PA_UNAUTHORIZED_RESULT_FROM_POLICIES", "blocked_by": "PolicyAgent",
                                      "message": "At least one policy returned UNAUTHORIZED.", "status": 403})
            if cid not in self.folha_de:
                return Resposta(404, {"message": "Not found highlights", "status": 404})
            if self.falhas and random.Random(f"falha|{cid}|{self.hoje}").random() < 0.004:
                return Resposta(500, {"message": "internal error", "status": 500})
            conteudo = [{"id": i, "position": k, "type": self.produtos[i]["tipo"]} for k, i in enumerate(self._ranking(cid), 1)]
            return Resposta(200, {"query_data": {"highlight_type": "BEST_SELLER", "criteria": "CATEGORY", "id": cid},
                                  "content": conteudo})
        if partes == ["items"]:
            saida = []
            for i in str(params.get("ids", "")).split(","):
                if self._nome_falha(i):
                    saida.append({"code": 403, "body": {"message": "forbidden"}})
                elif i in self.produtos:
                    saida.append({"code": 200, "body": {"id": i, "title": self.produtos[i]["nome"], "permalink": ""}})
                else:
                    saida.append({"code": 404, "body": {"message": "not found"}})
            return Resposta(200, saida)
        if len(partes) == 2 and partes[0] in ("products", "user-products", "items"):
            i = partes[1]
            if self._nome_falha(i):
                return Resposta(403, {"message": "forbidden"})
            if i in self.produtos:
                return Resposta(200, {"id": i, "name": self.produtos[i]["nome"]})
            return Resposta(404, {"message": "not found"})
        if partes and partes[0] == "trends":
            gid = partes[2] if len(partes) > 2 else "MLB"
            if gid != "MLB" and gid not in self.folha_de:
                return Resposta(404, {"message": "Not found public trends"})
            return Resposta(200, [{"keyword": kw, "url": f"https://lista.mercadolivre.com.br/{kw.replace(' ', '-')}#trend"}
                                  for kw in self._buscas(gid)])
        return Resposta(404, {"message": f"rota simulada inexistente: {caminho}"})

    def _nome_falha(self, i: str) -> bool:
        """5% dos nomes falham no primeiro pedido, para testar a nova tentativa."""
        if not self.falhas:
            return False
        with self._trava:
            vezes = self._pedidos_nome.get(i, 0)
            self._pedidos_nome[i] = vezes + 1
        return vezes == 0 and random.Random(f"nome|{i}").random() < 0.05
