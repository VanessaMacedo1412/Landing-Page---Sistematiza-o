#!/usr/bin/env python3
"""Ferramenta de linha de comando para consultar processos no Comprot."""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from dataclasses import dataclass
from datetime import date, datetime, time as dtime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests

try:
    from zoneinfo import ZoneInfo  # type: ignore
except ImportError:  # pragma: no cover
    ZoneInfo = None  # type: ignore

BASE_URL = "https://comprot.fazenda.gov.br/comprotegov"
CAPTCHA_CONFIG_ENDPOINT = f"{BASE_URL}/api/config/captcha"
PROCESSO_ENDPOINT = f"{BASE_URL}/api/processo"
DEFAULT_CNPJ = "00.000.000/0001-91"
DEFAULT_DATE_FMT = "%Y-%m-%d"
PAGE_SIZE = 30


def _br_timezone() -> timezone:
    if ZoneInfo is not None:
        try:
            return ZoneInfo("America/Sao_Paulo")  # type: ignore[arg-type]
        except Exception:  # pragma: no cover
            pass
    return timezone.utc


BRAZIL_TZ = _br_timezone()


@dataclass
class CaptchaConfig:
    site_key: str
    js_url: str


class CaptchaTokenProvider:
    """Simple helper to manage manual captcha tokens."""

    def __init__(self, initial_token: Optional[str] = None) -> None:
        self._initial_token = (initial_token or "").strip() or None
        self._printed_instructions = False

    def next_token(self, page_index: int, config: CaptchaConfig) -> str:
        if self._initial_token:
            token = self._initial_token
            self._initial_token = None
            return token

        if not self._printed_instructions:
            self._print_instructions(config)
            self._printed_instructions = True

        token = input(
            f"Enter hCaptcha token for request #{page_index + 1} (empty to abort): "
        ).strip()
        if not token:
            raise KeyboardInterrupt("Captcha token not provided")
        return token

    @staticmethod
    def _print_instructions(config: CaptchaConfig) -> None:
        message = f"""
A fresh hCaptcha token is required for every call to the official API.
1. Open https://comprot.fazenda.gov.br/comprotegov/site/index.html#ajax/processo-consulta.html in your browser.
2. Start a new consultation (CNPJ mode) and when the captcha modal appears solve the challenge.
3. After solving, run `hcaptcha.getResponse()` in the browser DevTools console or read the hidden input with id `captcha-response`.
4. Paste the resulting token below when prompted. The token expires quickly, so solve only when the script requests it.

Site key reported by the API: {config.site_key}
Script URL: {config.js_url}
"""
        print(message.strip())


class ProcessoClient:
    def __init__(self, session: Optional[requests.Session] = None) -> None:
        self.session = session or requests.Session()

    def fetch_captcha_config(self) -> CaptchaConfig:
        resp = self.session.get(CAPTCHA_CONFIG_ENDPOINT, timeout=10)
        resp.raise_for_status()
        payload = resp.json()
        return CaptchaConfig(
            site_key=payload.get("hcaptchaSiteKey", ""),
            js_url=payload.get("hcaptchaUrlJavascript", ""),
        )

    def consultar(
        self,
        params: Dict[str, Any],
        captcha_token: str,
    ) -> Dict[str, Any]:
        headers = {"Captcha": json.dumps({"response": captcha_token})}
        resp = self.session.get(
            PROCESSO_ENDPOINT,
            params=params,
            headers=headers,
            timeout=30,
        )
        if resp.status_code == 422:
            raise RuntimeError("Captcha rejected: try solving a new challenge.")
        resp.raise_for_status()
        return resp.json()


def sanitize_cnpj(raw: str) -> str:
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) != 14:
        raise ValueError("CNPJ must contain 14 digits")
    return digits


def mask_cnpj(digits: str) -> str:
    return f"{digits[:2]}.{digits[2:5]}.{digits[5:8]}/{digits[8:12]}-{digits[12:]}"


def parse_date(value: str) -> date:
    try:
        return datetime.strptime(value, DEFAULT_DATE_FMT).date()
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def date_to_epoch_ms(value: date) -> int:
    dt = datetime.combine(value, dtime.min, tzinfo=BRAZIL_TZ)
    return int(dt.timestamp() * 1000)


def build_payload(cnpj: str, start: date, end: date) -> Dict[str, Any]:
    if start > end:
        raise ValueError("Start date must be before end date")
    payload: Dict[str, Any] = {
        "cpfCnpj": cnpj,
        "cpfCnpjComMascara": mask_cnpj(cnpj),
        "nomeInteressado": "",
        "tipoPesquisa": "cnpj",
        "dataInicial": date_to_epoch_ms(start),
        "dataFinal": date_to_epoch_ms(end),
        "numeroUltimoProcesso": None,
    }
    return payload


def collect_processos(
    client: ProcessoClient,
    payload: Dict[str, Any],
    captcha_provider: CaptchaTokenProvider,
    config: CaptchaConfig,
) -> Dict[str, Any]:
    aggregated: List[Dict[str, Any]] = []
    total_esperado: Optional[int] = None
    pagina = 0

    while True:
        token = captcha_provider.next_token(pagina, config)
        params = {k: v for k, v in payload.items() if v is not None}
        result = client.consultar(params, token)
        processos = result.get("processos") or []
        total_esperado = total_esperado or result.get("totalDeProcessosEncontrados", 0)
        aggregated.extend(processos)

        print(
            f"Pagina {pagina + 1}: {len(processos)} processos retornados (total acumulado {len(aggregated)}/{total_esperado})."
        )

        if not processos or len(processos) < PAGE_SIZE or len(aggregated) >= total_esperado:
            break

        last = processos[-1].get("numeroProcessoEditado") or ""
        digits = re.sub(r"\D", "", last)
        if not digits:
            print("Nao foi possivel identificar o numero do ultimo processo; interrompendo.")
            break
        payload["numeroUltimoProcesso"] = digits
        pagina += 1
        time.sleep(1)

    return {
        "totalSolicitado": total_esperado or len(aggregated),
        "totalColetado": len(aggregated),
        "processos": aggregated,
    }


def save_json(data: Dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handler:
        json.dump(data, handler, ensure_ascii=False, indent=2)
    print(f"JSON salvo em {path}")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Consulta processos no Comprot (requer hCaptcha resolvido manualmente)",
    )
    parser.add_argument(
        "--cnpj",
        default=DEFAULT_CNPJ,
        help="CNPJ alvo. Aceita numeros com ou sem mascara.",
    )
    parser.add_argument(
        "--start-date",
        default="2000-01-01",
        help=f"Data inicial (formato {DEFAULT_DATE_FMT}).",
    )
    parser.add_argument(
        "--end-date",
        default=date.today().strftime(DEFAULT_DATE_FMT),
        help=f"Data final (formato {DEFAULT_DATE_FMT}).",
    )
    parser.add_argument(
        "--captcha-token",
        default=None,
        help="Token hCaptcha opcional para a primeira chamada (normalmente deixa-se em branco).",
    )
    parser.add_argument(
        "--output",
        default="processos.json",
        help="Arquivo de saida (JSON).",
    )

    args = parser.parse_args(argv)

    try:
        cnpj_digits = sanitize_cnpj(args.cnpj)
        start_date = parse_date(args.start_date)
        end_date = parse_date(args.end_date)
    except (ValueError, argparse.ArgumentTypeError) as exc:
        parser.error(str(exc))

    client = ProcessoClient()
    captcha_config = client.fetch_captcha_config()
    payload = build_payload(cnpj_digits, start_date, end_date)
    captcha_tokens = CaptchaTokenProvider(args.captcha_token)

    try:
        resultado = collect_processos(client, payload, captcha_tokens, captcha_config)
    except KeyboardInterrupt:
        print("Processo interrompido pelo usuario.")
        return 1
    except Exception as exc:  # pragma: no cover
        print(f"Erro ao consultar processos: {exc}", file=sys.stderr)
        return 2

    save_json(
        {
            "cnpj": mask_cnpj(cnpj_digits),
            "periodo": {
                "inicio": args.start_date,
                "fim": args.end_date,
            },
            **resultado,
        },
        Path(args.output),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
