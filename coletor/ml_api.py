"""Cliente mínimo da API do Mercado Livre: ritmo, novas tentativas e renovação do token."""

from __future__ import annotations

import random
import threading
import time

import requests

from . import config


class ErroToken(RuntimeError):
    """O refresh token não serve mais (vencido, já usado ou revogado)."""


class Ritmo:
    """Garante no máximo N chamadas por segundo, mesmo com várias threads."""

    def __init__(self, por_segundo: float):
        self.intervalo = 1.0 / por_segundo if por_segundo and por_segundo > 0 else 0.0
        self._proxima = 0.0
        self._trava = threading.Lock()

    def esperar(self) -> None:
        if not self.intervalo:
            return
        with self._trava:
            agora = time.monotonic()
            espera = self._proxima - agora
            self._proxima = max(agora, self._proxima) + self.intervalo
        if espera > 0:
            time.sleep(espera)


def _json(resposta):
    try:
        return resposta.json()
    except ValueError:
        return None


def _retry_after(resposta) -> float | None:
    valor = resposta.headers.get("Retry-After") if resposta.headers else None
    try:
        return min(float(valor), 120.0) if valor else None
    except ValueError:
        return None


def renovar_token(client_id: str, client_secret: str, refresh_token: str, sessao=None) -> dict:
    """Troca o refresh token por um access token novo (6 h) e um refresh token novo.

    O refresh token do Mercado Livre só pode ser usado uma vez: guarde o novo que volta aqui.
    """
    s = sessao or requests.Session()
    resposta = s.post(
        f"{config.API}/oauth/token",
        data={
            "grant_type": "refresh_token",
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
        },
        headers={"accept": "application/json", "content-type": "application/x-www-form-urlencoded"},
        timeout=config.TIMEOUT_S,
    )
    corpo = _json(resposta)
    if resposta.status_code != 200 or not isinstance(corpo, dict):
        detalhe = ""
        if isinstance(corpo, dict):
            detalhe = corpo.get("error") or corpo.get("message") or ""
        raise ErroToken(
            f"O Mercado Livre recusou o refresh token (HTTP {resposta.status_code}"
            f"{': ' + str(detalhe) if detalhe else ''})."
        )
    if not corpo.get("access_token") or not corpo.get("refresh_token"):
        raise ErroToken(
            "A resposta veio sem access_token ou sem refresh_token. "
            "Confira se o app tem o escopo offline_access."
        )
    return corpo


class ClienteML:
    """GET na API com o token no cabeçalho, no ritmo configurado e com novas tentativas."""

    def __init__(self, access_token: str, sessao=None, por_segundo: float | None = None, espera_base: float = 1.0):
        self.s = sessao or requests.Session()
        self.s.headers.update(
            {
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json",
                "User-Agent": "radar-ml/1.0",
            }
        )
        self.ritmo = Ritmo(config.CHAMADAS_POR_SEGUNDO if por_segundo is None else por_segundo)
        self.espera_base = espera_base
        self.chamadas = 0
        self._trava = threading.Lock()

    def get(self, caminho: str, params: dict | None = None) -> tuple[int, object]:
        """Devolve (status HTTP, corpo JSON). Status 0 = sem resposta (rede)."""
        url = caminho if caminho.startswith("https://") else f"{config.API}{caminho}"
        status, corpo = 0, None
        for tentativa in range(config.TENTATIVAS):
            self.ritmo.esperar()
            with self._trava:
                self.chamadas += 1
            try:
                resposta = self.s.get(url, params=params, timeout=config.TIMEOUT_S)
            except requests.RequestException:
                status, corpo = 0, None
                self._dormir(tentativa)
                continue
            status, corpo = resposta.status_code, _json(resposta)
            if status == 429 or status >= 500:
                self._dormir(tentativa, _retry_after(resposta))
                continue
            return status, corpo
        return status, corpo

    def _dormir(self, tentativa: int, espera: float | None = None) -> None:
        if tentativa >= config.TENTATIVAS - 1 or not self.espera_base:
            return
        time.sleep(espera if espera else self.espera_base * (2**tentativa) + random.random())
