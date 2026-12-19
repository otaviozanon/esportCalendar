"""
Web scraping de partidas (egamersworld primario + tips.gg fallback) com fallback automatico entre APIs.
egamersworld usa Scrape.do direto (Bright Data bloqueia por politica de gambling).
tips.gg usa Bright Data (5k req/mes) com Scrape.do (1k req/mes) como fallback.
CS2 usa a API publica da Liquipedia (sem API paga) antes de qualquer um dos dois.
"""

import json
import re
import time
from datetime import datetime, date
from typing import Optional, List, Tuple, Set
from enum import Enum

import pytz
import requests
from bs4 import BeautifulSoup

from config import (
    SCRAPE_DO_API_KEY,
    SCRAPE_DO_URL,
    SCRAPE_DO_GEO_CODE,
    BRIGHT_DATA_API_KEY,
    BRIGHT_DATA_URL,
    BRIGHT_DATA_ZONE,
    MAX_RETRIES,
    RETRY_BACKOFF,
    SOURCE_MARKER,
    SOURCE_MARKER_EGAMERSWORLD,
    EGAMERSWORLD_BASE_URL,
    EGAMERSWORLD_FETCH_ATTEMPTS,
    EGAMERSWORLD_RETRY_DELAY,
    BR_TZ_NAME,
    match_has_allowed_team,
    LIQUIPEDIA_CS2_API,
    LIQUIPEDIA_CS2_PAGE,
    LIQUIPEDIA_USER_AGENT,
    SOURCE_MARKER_LIQUIPEDIA,
    LIQUIPEDIA_FETCH_ATTEMPTS,
    LIQUIPEDIA_RETRY_DELAY,
)


class ScraperAPI(str, Enum):
    """APIs de scraping disponiveis."""
    BRIGHT_DATA = "brightdata"
    SCRAPE_DO = "scrapedo"
from config import GameConfig, ScrapStats, ScrapedMatch
from calendar_manager import build_stable_uid, create_event
from logger import setup_logger

BR_TZ = pytz.timezone(BR_TZ_NAME)
logger = setup_logger("scraper")

# Session reutilizavel para keep-alive
_session = requests.Session()
_last_request_time = 0.0
MIN_REQUEST_INTERVAL = 1.0

# API ativa (comeca com BrightData, faz fallback para Scrape.do se falhar)
_active_api: ScraperAPI = ScraperAPI.BRIGHT_DATA
_brightdata_failed_count = 0
_max_brightdata_failures = 3  # Apos 3 falhas consecutivas, usa Scrape.do
_auth_failures: Set[str] = set()


def record_auth_failure(provider: str) -> None:
    """Registra provedor que retornou HTTP 401 (chave invalida/expirada/sem credito)."""
    _auth_failures.add(provider)


def get_auth_failures() -> Set[str]:
    """Retorna provedores com falha de autenticacao nesta execucao."""
    return set(_auth_failures)


def get_active_api() -> ScraperAPI:
    """Retorna API ativa (com fallback automatico)."""
    return _active_api


def set_active_api(api: ScraperAPI) -> None:
    """Define API ativa."""
    global _active_api
    _active_api = api
    logger.info(f"🔄 API ativa: {api.value.upper()}")


def build_url_for_day(base_path: str, target_date: date) -> str:
    """Monta URL da pagina de partidas para uma data especifica no formato DD-MM-YYYY."""
    date_str = target_date.strftime("%d-%m-%Y")
    return f"{base_path}{date_str}/"


def _fetch_brightdata(url: str, timeout: int = 60) -> Optional[str]:
    """Busca via Bright Data Web Unlocker API."""
    if not BRIGHT_DATA_API_KEY:
        logger.error("❌ Bright Data API key nao configurada")
        return None

    headers = {
        "Authorization": f"Bearer {BRIGHT_DATA_API_KEY}",
        "Content-Type": "application/json"
    }

    payload = {
        "zone": BRIGHT_DATA_ZONE,
        "url": url,
        "format": "raw"
    }

    try:
        response = _session.post(BRIGHT_DATA_URL, headers=headers, json=payload, timeout=timeout)
        response.raise_for_status()
        return response.text
    except requests.exceptions.HTTPError as e:
        status = e.response.status_code
        if status == 401:
            record_auth_failure("Bright Data")
        # Erros que indicam limite atingido ou necessidade de fallback
        if status in [402, 429, 403]:
            logger.warning(f"⚠️  Bright Data erro {status} (limite/bloqueio) - usando fallback")
            return None
        raise
    except Exception:
        raise


def _fetch_scrapedo(url: str, timeout: int = 60, render: bool = True) -> Optional[str]:
    """Busca via Scrape.do. render=False le o HTML bruto (mais barato e sem esperar hidratacao)."""
    if not SCRAPE_DO_API_KEY:
        logger.error("❌ Scrape.do API key nao configurada")
        return None

    params = {
        "token": SCRAPE_DO_API_KEY,
        "url": url,
        "geoCode": SCRAPE_DO_GEO_CODE,
    }
    if render:
        params["render"] = "true"

    response = _session.get(SCRAPE_DO_URL, params=params, timeout=timeout)
    if response.status_code == 401:
        record_auth_failure("Scrape.do")
    response.raise_for_status()
    return response.text


def fetch_with_retry(
    url: str,
    max_retries: int = MAX_RETRIES,
    force_api: Optional[ScraperAPI] = None,
    render: bool = True,
) -> Optional[str]:
    """
    Busca pagina com retry e fallback automatico entre APIs.
    Tenta Bright Data primeiro, faz fallback para Scrape.do se falhar.
    force_api: ignora a API ativa e usa a informada (egamersworld so funciona via Scrape.do).
    """
    global _last_request_time, _brightdata_failed_count

    for attempt in range(max_retries):
        try:
            # Rate limiting
            elapsed = time.time() - _last_request_time
            if elapsed < MIN_REQUEST_INTERVAL:
                time.sleep(MIN_REQUEST_INTERVAL - elapsed)

            timeout = 60 if attempt == 0 else 90

            api = force_api if force_api is not None else _active_api

            # Tenta API ativa
            if api == ScraperAPI.BRIGHT_DATA:
                try:
                    html = _fetch_brightdata(url, timeout)
                    if html:
                        _last_request_time = time.time()
                        _brightdata_failed_count = 0  # Reset contador de falhas
                        return html
                    else:
                        # Bright Data retornou None (limite atingido)
                        _brightdata_failed_count += 1
                        if _brightdata_failed_count >= _max_brightdata_failures:
                            logger.warning(
                                f"⚠️  Bright Data falhou {_brightdata_failed_count}x "
                                f"- mudando para Scrape.do permanentemente"
                            )
                            set_active_api(ScraperAPI.SCRAPE_DO)
                        # Tenta Scrape.do como fallback
                        logger.info("🔄 Tentando Scrape.do como fallback...")
                        html = _fetch_scrapedo(url, timeout, render=render)
                except Exception as e:
                    logger.warning(f"Bright Data erro: {type(e).__name__} - tentando Scrape.do")
                    _brightdata_failed_count += 1
                    html = _fetch_scrapedo(url, timeout, render=render)
            else:
                # Scrape.do como API principal
                html = _fetch_scrapedo(url, timeout, render=render)

            if html:
                _last_request_time = time.time()
                return html

        except requests.exceptions.HTTPError as e:
            logger.warning(
                f"HTTP {e.response.status_code} ao buscar {url} "
                f"(tentativa {attempt + 1}/{max_retries})"
            )
        except requests.exceptions.Timeout:
            logger.warning(f"Timeout ao buscar {url} (tentativa {attempt + 1}/{max_retries})")
        except (requests.exceptions.RequestException, ConnectionError) as e:
            logger.warning(
                f"Erro ao buscar {url}: {type(e).__name__} "
                f"(tentativa {attempt + 1}/{max_retries})"
            )

        if attempt < max_retries - 1:
            wait_time = RETRY_BACKOFF**attempt
            logger.info(f"Aguardando {wait_time:.1f}s antes de retry...")
            time.sleep(wait_time)

    return None


def parse_event_time(match_time_str: str) -> Optional[datetime]:
    """Converte string ISO 8601 para datetime UTC. Retorna None se invalido."""
    try:
        dt = datetime.fromisoformat(match_time_str.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = pytz.utc.localize(dt)
        return dt.astimezone(pytz.utc)
    except Exception:
        return None


def clean_tournament_name(raw_name: str, team1: str, team2: str) -> str:
    match_prefix = f"{team1} vs {team2}"
    if raw_name.startswith(match_prefix):
        raw_name = raw_name[len(match_prefix):].strip()
        if raw_name.startswith(","):
            raw_name = raw_name[1:].strip()
    return raw_name


def scrape_days_for_game(
    game_key: str,
    cfg: GameConfig,
    target_days: List[date],
    existing_uids: Set[str],
) -> Tuple[List, ScrapStats]:
    """Scrapeia partidas para dias-alvo. Filtra por times permitidos, gera eventos ICS. Retorna (eventos, stats)."""
    stats = ScrapStats()
    new_events = []

    for target_day in target_days:
        url = build_url_for_day(cfg.base_path, target_day)
        html = fetch_with_retry(url)

        if not html:
            continue

        try:
            # Usa lxml parser (2-3x mais rapido que html.parser) com fallback
            try:
                soup = BeautifulSoup(html, "lxml")
            except Exception:
                soup = BeautifulSoup(html, "html.parser")

            scripts = soup.find_all("script", {"type": "application/ld+json"})
        except Exception as e:
            logger.warning(
                f"Erro ao parsear HTML de {target_day.strftime('%d/%m/%Y')}: "
                f"{type(e).__name__}"
            )
            continue

        stats.scripts_total += len(scripts)

        now_utc = datetime.now(pytz.utc)

        for script in scripts:
            try:
                # Validar se script.string existe antes de parsear
                if not script.string:
                    continue
                data = json.loads(script.string)
            except json.JSONDecodeError:
                continue

            if not isinstance(data, dict):
                continue

            events = data.get("@graph", []) or [data]

            for event in events:
                if event.get("@type") != "SportsEvent":
                    continue

                competitors = event.get("competitor", [])

                # Validar competitors antes de acessar
                if not isinstance(competitors, list) or len(competitors) < 2:
                    continue

                team1_raw = competitors[0].get("name", "")
                team2_raw = competitors[1].get("name", "")

                if not team1_raw or not team2_raw:
                    continue

                if "TBD" in team1_raw or "TBD" in team2_raw:
                    stats.skipped_tbd += 1
                    continue

                match_time_utc = parse_event_time(event.get("startDate", ""))
                if not match_time_utc:
                    continue

                if match_time_utc < now_utc:
                    stats.skipped_past += 1
                    continue

                if not match_has_allowed_team(team1_raw, team2_raw, cfg):
                    stats.skipped_not_allowed += 1
                    continue

                event_summary = f"{cfg.prefix}{team1_raw} vs {team2_raw}"
                description = clean_tournament_name(event.get("name", ""), team1_raw, team2_raw)
                organizer_name = event.get("organizer", {}).get("name", "")
                match_url = event.get("url", "")

                if match_url and not match_url.startswith("http"):
                    match_url = f"https://tips.gg{match_url}"

                event_uid = build_stable_uid(
                    game_key=game_key,
                    event_summary=event_summary,
                    match_time_utc=match_time_utc,
                    tournament_desc=description,
                    organizer_name=organizer_name,
                    match_url=match_url,
                )

                if event_uid in existing_uids:
                    continue

                match_time_br = match_time_utc.astimezone(BR_TZ)
                stats.matches.append(
                    ScrapedMatch(
                        teams=f"{team1_raw} x {team2_raw}",
                        time=match_time_br.strftime("%H:%M"),
                        date=target_day.strftime("%d/%m"),
                        game=game_key,
                    )
                )

                event_description = (
                    f"\U0001f3c6 {description}\n"
                    f"\U0001f310 {match_url}\n"
                    f"{SOURCE_MARKER}"
                )

                cal_event = create_event(
                    summary=event_summary,
                    start_utc=match_time_utc,
                    description=event_description,
                    uid=event_uid,
                )

                new_events.append(cal_event)
                existing_uids.add(event_uid)
                stats.added += 1

    return new_events, stats


_RSC_CHUNK_RE = re.compile(r'self\.__next_f\.push\(\[1,"((?:[^"\\]|\\.)*)"\]\)')
_RSC_MATCH_RE = re.compile(r'"slug":"([^"]+)","start_date":"([^"]+)","status":"([^"]+)"')


def _json_string(raw: str) -> str:
    """Decodifica uma string JSON ja extraida do payload."""
    try:
        return json.loads(f'"{raw}"')
    except json.JSONDecodeError:
        return raw


def parse_egamersworld_matches(html: str) -> List[dict]:
    """
    Extrai partidas do payload RSC (Next.js) do HTML bruto do egamersworld.
    O start_date vem em UTC, entao nao depende de render/hidratacao nem de fuso.
    """
    chunks = _RSC_CHUNK_RE.findall(html or "")
    blob = "".join(_json_string(c) for c in chunks)
    matches = []
    seen = set()

    for m in _RSC_MATCH_RE.finditer(blob):
        slug, start_raw, status = m.groups()
        key = (slug, start_raw)
        if key in seen:
            continue
        seen.add(key)

        away_pos = blob.rfind('"away_team":{', 0, m.start())
        home_pos = blob.rfind('"home_team":{', 0, m.start())
        away = re.search(
            r'"away_team":\{[^{}]*?"name":"((?:[^"\\]|\\.)*)"',
            blob[away_pos:m.start()],
        ) if away_pos != -1 else None
        home = re.search(
            r'"home_team":\{[^{}]*?"name":"((?:[^"\\]|\\.)*)"',
            blob[home_pos:m.start()],
        ) if home_pos != -1 else None

        # O torneio fica depois do status, no mesmo objeto da partida.
        tail_end = blob.find('"slug":"', m.end())
        tail = blob[m.end():tail_end if tail_end != -1 else m.end() + 2000]
        tournament = re.search(
            r'"tournament":\{"_id":"([^"]*)".*?"title":"((?:[^"\\]|\\.)*)"',
            tail,
            re.S,
        )

        matches.append({
            "slug": slug,
            "status": status,
            "start_utc": parse_event_time(start_raw),
            "home": _json_string(home.group(1)) if home else "",
            "away": _json_string(away.group(1)) if away else "",
            "tournament_id": tournament.group(1) if tournament else "",
            "tournament": _json_string(tournament.group(2)) if tournament else "",
        })

    return matches


def scrape_egamersworld(
    game_key: str,
    cfg: GameConfig,
    url: str,
    existing_uids: Set[str],
) -> Tuple[List, ScrapStats]:
    """
    Scrapeia partidas de egamersworld (pagina 'upcoming-matches'). Fonte primaria.
    Pega TODAS as partidas futuras da pagina (sem janela de dias), ja que o scraper
    roda varias vezes ao dia e o dedup mantem o horario mais recente em remarcacoes.
    Retorna (eventos, stats). Levanta excecao se fetch ou parse falhar, para que o
    chamador acione o fallback para tips.gg.
    """
    stats = ScrapStats()
    new_events = []

    # Le o HTML bruto (sem render): o payload RSC do Next.js ja traz as partidas
    # e o start_date em UTC. Se vier vazio, re-tenta antes de cair no tips.gg.
    matches = []
    for attempt in range(EGAMERSWORLD_FETCH_ATTEMPTS):
        html = fetch_with_retry(url, force_api=ScraperAPI.SCRAPE_DO, render=False)
        matches = parse_egamersworld_matches(html or "")
        if matches:
            break

        logger.info(
            f"egamersworld: 0 partidas (tentativa {attempt + 1}/{EGAMERSWORLD_FETCH_ATTEMPTS}) - re-tentando..."
        )
        time.sleep(EGAMERSWORLD_RETRY_DELAY)

    if not matches:
        raise RuntimeError("egamersworld: nenhuma partida encontrada (payload RSC ausente?)")

    stats.scripts_total = len(matches)

    game_path = url.split("egamersworld.com/", 1)[1].split("/", 1)[0]
    now_utc = datetime.now(pytz.utc)

    for match in matches:
        try:
            team1_raw = match["home"]
            team2_raw = match["away"]
            match_time_utc = match["start_utc"]

            if not team1_raw or not team2_raw or not match_time_utc:
                stats.skipped_invalid += 1
                continue

            if "TBD" in team1_raw or "TBD" in team2_raw:
                stats.skipped_tbd += 1
                continue

            if match_time_utc < now_utc:
                stats.skipped_past += 1
                continue

            if not match_has_allowed_team(team1_raw, team2_raw, cfg):
                stats.skipped_not_allowed += 1
                continue

            tournament = match["tournament"]
            match_url = (
                f"{EGAMERSWORLD_BASE_URL}/{game_path}/match/"
                f"{match['tournament_id']}/{match['slug']}"
            )

            event_summary = f"{cfg.prefix}{team1_raw} vs {team2_raw}"

            event_uid = build_stable_uid(
                game_key=game_key,
                event_summary=event_summary,
                match_time_utc=match_time_utc,
                tournament_desc=tournament,
                organizer_name="",
                match_url=match_url,
            )

            if event_uid in existing_uids:
                continue

            match_time_br = match_time_utc.astimezone(BR_TZ)
            stats.matches.append(
                ScrapedMatch(
                    teams=f"{team1_raw} x {team2_raw}",
                    time=match_time_br.strftime("%H:%M"),
                    date=match_time_br.strftime("%d/%m"),
                    game=game_key,
                )
            )

            event_description = (
                f"\U0001f3c6 {tournament}\n"
                f"\U0001f310 {match_url}\n"
                f"{SOURCE_MARKER_EGAMERSWORLD}"
            )

            cal_event = create_event(
                summary=event_summary,
                start_utc=match_time_utc,
                description=event_description,
                uid=event_uid,
            )

            new_events.append(cal_event)
            existing_uids.add(event_uid)
            stats.added += 1

        except Exception:
            continue

    return new_events, stats


# ==================== LIQUIPEDIA (CS2) ====================

def fetch_liquipedia_page(
    page: str = LIQUIPEDIA_CS2_PAGE,
    timeout: int = 60,
) -> str:
    """
    Busca o HTML renderizado de uma pagina de Liquipedia via api.php.
    Chamada direta, sem proxy nem API paga: o endpoint da API nao tem challenge.
    Retry em 429 (IP compartilhado do CI costuma apanhar do rate limit).
    """
    for attempt in range(LIQUIPEDIA_FETCH_ATTEMPTS):
        response = _session.get(
            LIQUIPEDIA_CS2_API,
            params={
                "action": "parse",
                "page": page,
                "prop": "text",
                "format": "json",
                "formatversion": "2",
            },
            headers={"User-Agent": LIQUIPEDIA_USER_AGENT},
            timeout=timeout,
        )
        if response.status_code == 429 and attempt < LIQUIPEDIA_FETCH_ATTEMPTS - 1:
            delay = int(response.headers.get("Retry-After", LIQUIPEDIA_RETRY_DELAY))
            logger.warning(
                f"Liquipedia 429 (tentativa {attempt + 1}/{LIQUIPEDIA_FETCH_ATTEMPTS}) "
                f"- aguardando {delay}s"
            )
            time.sleep(delay)
            continue

        response.raise_for_status()
        data = response.json()

        if "error" in data:
            raise RuntimeError(f"Liquipedia API: {data['error'].get('info', 'erro desconhecido')}")

        return data["parse"]["text"]

    raise RuntimeError("Liquipedia API: tentativas esgotadas")


def parse_liquipedia_matches(html: str) -> List[dict]:
    """
    Extrai partidas dos cards do ticker de Liquipedia:Matches.
    O data-match-timestamp e unix absoluto, entao o fuso do runner nao importa.
    """
    try:
        soup = BeautifulSoup(html or "", "lxml")
    except Exception:
        soup = BeautifulSoup(html or "", "html.parser")

    matches = []
    for card in soup.select(".match-ticker-card"):
        try:
            timestamp = int(card["data-match-timestamp"])
        except (KeyError, TypeError, ValueError):
            continue

        names = []
        for opponent in card.select(".match-ticker-card__opponent"):
            node = opponent.select_one(".team-name") or opponent.select_one(".team-shortname")
            names.append(node.get_text(strip=True) if node else "")

        if len(names) < 2:
            continue

        tournament_node = card.select_one(".match-ticker-card-tournament-name")
        link = card.select_one(".match-ticker-card-tournament-name a[href]")
        href = link.get("href", "") if link else ""
        if href and not href.startswith("http"):
            href = f"https://liquipedia.net{href}"

        matches.append({
            "timestamp": timestamp,
            "start_utc": datetime.fromtimestamp(timestamp, pytz.utc),
            "team1": names[0],
            "team2": names[1],
            "tournament": tournament_node.get_text(strip=True) if tournament_node else "",
            "url": href,
        })

    return matches


def scrape_liquipedia(
    game_key: str,
    cfg: GameConfig,
    existing_uids: Set[str],
) -> Tuple[List, ScrapStats]:
    """
    Scrapeia CS2 na Liquipedia (fonte primaria). Levanta excecao se o fetch ou o
    parse falharem, para que o chamador acione o fallback egamersworld/tips.gg.
    """
    stats = ScrapStats()
    new_events = []

    matches = parse_liquipedia_matches(fetch_liquipedia_page())
    if not matches:
        raise RuntimeError("Liquipedia: nenhuma partida encontrada (markup do ticker mudou?)")

    stats.scripts_total = len(matches)

    now_utc = datetime.now(pytz.utc)

    for match in matches:
        try:
            team1_raw = match["team1"]
            team2_raw = match["team2"]
            match_time_utc = match["start_utc"]

            if not team1_raw or not team2_raw:
                stats.skipped_invalid += 1
                continue

            if "TBD" in team1_raw or "TBD" in team2_raw:
                stats.skipped_tbd += 1
                continue

            if match_time_utc < now_utc:
                stats.skipped_past += 1
                continue

            if not match_has_allowed_team(team1_raw, team2_raw, cfg):
                stats.skipped_not_allowed += 1
                continue

            tournament = match["tournament"]
            # Fragmento com o timestamp: sem ele todas as partidas do mesmo torneio
            # compartilhariam a URL e dedupe_by_url manteria so uma.
            match_url = f"{match['url']}#m{match['timestamp']}" if match["url"] else ""

            event_summary = f"{cfg.prefix}{team1_raw} vs {team2_raw}"

            event_uid = build_stable_uid(
                game_key=game_key,
                event_summary=event_summary,
                match_time_utc=match_time_utc,
                tournament_desc=tournament,
                organizer_name="",
                match_url=match_url,
            )

            if event_uid in existing_uids:
                continue

            match_time_br = match_time_utc.astimezone(BR_TZ)
            stats.matches.append(
                ScrapedMatch(
                    teams=f"{team1_raw} x {team2_raw}",
                    time=match_time_br.strftime("%H:%M"),
                    date=match_time_br.strftime("%d/%m"),
                    game=game_key,
                )
            )

            event_description = (
                f"\U0001f3c6 {tournament}\n"
                f"\U0001f310 {match_url}\n"
                f"{SOURCE_MARKER_LIQUIPEDIA}"
            )

            cal_event = create_event(
                summary=event_summary,
                start_utc=match_time_utc,
                description=event_description,
                uid=event_uid,
            )

            new_events.append(cal_event)
            existing_uids.add(event_uid)
            stats.added += 1

        except Exception:
            continue

    return new_events, stats
