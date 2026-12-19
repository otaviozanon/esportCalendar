"""
Esport Calendar Scraper - Raspa eventos de esports e gera calendario ICS.
Suporta CS2, Valorant, Rocket League, League of Legends.

Fonte primaria CS2: Liquipedia (gratis). Demais jogos: egamersworld. Fallback: tips.gg.
CS2 raspa sempre hoje e amanha (2 dias) em cada execucao.
Ponto de entrada principal. Delega orquestracao para os modulos especializados.
"""

import json
import os
import sys
import time
from datetime import datetime, timedelta, date
from typing import List

import pytz
import requests

from config import (
    CALENDAR_FILENAME,
    DELETE_OLDER_THAN_DAYS,
    CS2_TEAMS,
    CS2_EXCLUSIONS,
    VALORANT_TEAMS,
    ROCKET_LEAGUE_TEAMS,
    LOL_TEAMS,
    BR_TZ_NAME,
    STATE_FILE,
    CS2_RUN_INTERVAL_MINUTES_BRIGHTDATA,
    VAL_RL_LOL_RUN_HOURS_BRIGHTDATA,
    CS2_RUN_HOURS_SCRAPEDO,
    VAL_RL_LOL_RUN_HOURS_SCRAPEDO,
    SOURCE_MARKER_LIQUIPEDIA,
    GameConfig,
    GameKey,
    ScrapStats,
)
from logger import setup_logger
from calendar_manager import (
    load_calendar,
    save_calendar,
    get_existing_uids,
    dedupe_by_uid,
    dedupe_by_url,
    dedupe_by_matchup,
    prune_older_than,
    remove_events_by_prefix_except_source,
)
from scraper import (
    scrape_days_for_game,
    scrape_egamersworld,
    scrape_liquipedia,
    get_active_api,
    get_auth_failures,
    ScraperAPI,
)


BR_TZ = pytz.timezone(BR_TZ_NAME)

GAMES_CONFIG = {
    GameKey.CS2: GameConfig(
        prefix="[CS2] ",
        base_path="https://tips.gg/csgo/matches/",
        once_per_day=False,
        teams=CS2_TEAMS,
        exclusions=CS2_EXCLUSIONS,
    ),
    GameKey.VAL: GameConfig(
        prefix="[V] ",
        base_path="https://tips.gg/valorant/matches/",
        once_per_day=True,
        teams=VALORANT_TEAMS,
        exclusions=set(),
    ),
    GameKey.RL: GameConfig(
        prefix="[RL] ",
        base_path="https://tips.gg/rl/matches/",
        once_per_day=True,
        teams=ROCKET_LEAGUE_TEAMS,
        exclusions=set(),
    ),
    GameKey.LOL: GameConfig(
        prefix="[LOL] ",
        base_path="https://tips.gg/lol/matches/",
        once_per_day=True,
        teams=LOL_TEAMS,
        exclusions=set(),
    ),
}

# URLs da fonte primaria (egamersworld). tips.gg fica como fallback.
EGAMERSWORLD_GAMES = {
    GameKey.CS2: "https://pt.egamersworld.com/counterstrike/matches/upcoming-matches",
    GameKey.VAL: "https://pt.egamersworld.com/valorant/matches/upcoming-matches",
    GameKey.RL: "https://pt.egamersworld.com/rocketleague/matches/upcoming-matches",
    GameKey.LOL: "https://pt.egamersworld.com/lol/matches/upcoming-matches",
}


# ==================== GERENCIAMENTO DE ESTADO ====================

_state_cache: dict = None

def load_state() -> dict:
    """Carrega estado do arquivo state.json. Retorna dict vazio se inexistente. Com cache em memoria."""
    global _state_cache

    if _state_cache is not None:
        return _state_cache

    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                _state_cache = json.load(f)
                return _state_cache
        except (FileNotFoundError, json.JSONDecodeError, PermissionError) as e:
            logger = setup_logger("state")
            logger.warning(f"Falha ao carregar state.json: {e}")

    _state_cache = {"last_run": {}}
    return _state_cache


def save_state(state: dict) -> None:
    """Persiste estado em state.json. Atualiza cache."""
    global _state_cache

    try:
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2)
        _state_cache = state
    except (IOError, PermissionError) as e:
        raise IOError(f"Erro ao salvar state.json: {e}")


def get_run_config():
    """Retorna configuracao de frequencia baseada na API ativa."""
    active_api = get_active_api()

    if active_api == ScraperAPI.BRIGHT_DATA:
        return {
            "cs2_mode": "interval",  # A cada X minutos
            "cs2_interval_min": CS2_RUN_INTERVAL_MINUTES_BRIGHTDATA,
            "val_rl_lol_hours": VAL_RL_LOL_RUN_HOURS_BRIGHTDATA,
        }
    else:  # SCRAPE_DO
        return {
            "cs2_mode": "fixed_hours",  # Horarios fixos
            "cs2_hours": CS2_RUN_HOURS_SCRAPEDO,
            "val_rl_lol_hours": VAL_RL_LOL_RUN_HOURS_SCRAPEDO,
        }


def should_run_game(game_key: GameKey) -> bool:
    """Verifica se jogo deve rodar agora baseado na API ativa."""
    if os.getenv("FORCE_RUN") == "1":
        return True

    now = datetime.now(BR_TZ)
    config = get_run_config()
    state = load_state()

    # CS2: logica dinamica baseada na API
    if game_key == GameKey.CS2:
        last_run_str = state.get("last_run", {}).get(game_key)

        if not last_run_str:
            return True

        try:
            last_run = datetime.fromisoformat(last_run_str)

            # Bright Data: a cada X minutos
            if config["cs2_mode"] == "interval":
                minutes_since = (now - last_run).total_seconds() / 60
                return minutes_since >= config["cs2_interval_min"]

            # Scrape.do: horarios fixos
            else:
                cs2_hours = config["cs2_hours"]
                if now.hour not in cs2_hours:
                    return False
                return last_run.hour != now.hour or last_run.date() != now.date()

        except (ValueError, TypeError):
            return True

    # VAL/RL/LOL: horarios fixos baseados na API
    allowed_hours = config["val_rl_lol_hours"]

    if now.hour not in allowed_hours:
        return False

    last_run_str = state.get("last_run", {}).get(game_key)
    if not last_run_str:
        return True

    try:
        last_run = datetime.fromisoformat(last_run_str)
        # Permite se for horario diferente ou dia diferente
        return last_run.hour != now.hour or last_run.date() != now.date()
    except (ValueError, TypeError):
        return True


def mark_game_as_run(game_key: GameKey) -> None:
    """Marca jogo como executado com timestamp completo (controle de intervalo e hora)."""
    state = load_state()
    state.setdefault("last_run", {})

    state["last_run"][game_key] = datetime.now(BR_TZ).isoformat()

    save_state(state)


def get_cs2_target_days(today: date) -> List[date]:
    """Retorna dias-alvo para CS2: hoje e amanha, sempre."""
    return [today, today + timedelta(days=1)]


def merge_stats(aggregated: ScrapStats, stats: ScrapStats) -> None:
    """Soma os contadores de uma fonte no acumulado do jogo."""
    aggregated.scripts_total += stats.scripts_total
    aggregated.skipped_not_allowed += stats.skipped_not_allowed
    aggregated.skipped_tbd += stats.skipped_tbd
    aggregated.skipped_past += stats.skipped_past
    aggregated.skipped_invalid += stats.skipped_invalid
    aggregated.added += stats.added
    aggregated.matches.extend(stats.matches)


AUTH_ISSUE_TITLE = "⚠️ API key de scraping inválida/expirada (HTTP 401)"


def notify_auth_failure(providers, logger=None) -> bool:
    """Abre issue no GitHub avisando sobre HTTP 401; nao duplica issue aberta."""
    logger = logger or setup_logger("auth_alert")
    token = os.getenv("GITHUB_TOKEN")
    repo = os.getenv("GITHUB_REPOSITORY")
    if not token or not repo:
        logger.warning(f"401 em {', '.join(sorted(providers))} (GITHUB_TOKEN/repo ausente; sem issue)")
        return False

    api_url = f"https://api.github.com/repos/{repo}/issues"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    try:
        existing = requests.get(
            api_url, headers=headers, params={"state": "open", "per_page": 100}, timeout=15
        )
        existing.raise_for_status()
        if any(issue.get("title") == AUTH_ISSUE_TITLE for issue in existing.json()):
            return False

        body = (
            "As APIs de scraping retornaram HTTP 401 (chave invalida, expirada ou sem credito).\n\n"
            f"Provedores: {', '.join(sorted(providers))}\n\n"
            f"Atualize as secrets em https://github.com/{repo}/settings/secrets/actions "
            "e feche esta issue."
        )
        created = requests.post(
            api_url,
            headers=headers,
            json={
                "title": AUTH_ISSUE_TITLE,
                "body": body,
                "assignees": [repo.split("/")[0]],
            },
            timeout=15,
        )
        created.raise_for_status()
        logger.warning(f"Issue criada para alertar 401 em: {', '.join(sorted(providers))}")
        return True
    except Exception as e:
        logger.warning(f"Falha ao criar issue de alerta 401: {type(e).__name__}: {e}")
        return False


def main() -> bool:
    """Orquestrador principal. Carrega calendario, raspa partidas, gera eventos ICS e salva. Retorna True se sucesso."""
    logger = setup_logger("generate_ics")
    start_time = time.time()

    logger.info("=" * 60)
    logger.info("\U0001f680 INICIANDO GERACAO DE CALENDARIO")
    active_api = get_active_api()
    api_name = "Bright Data (5k/mês)" if active_api == ScraperAPI.BRIGHT_DATA else "Scrape.do (1k/mês)"
    logger.info(f"🌐 API ativa: {api_name}")
    logger.info("=" * 60)

    cal = load_calendar()
    state = load_state()
    now = datetime.now(BR_TZ)
    today = now.date()

    deduped = dedupe_by_uid(cal)
    if deduped > 0:
        logger.info(f"\U0001f5d1\ufe0f  Removidos {deduped} eventos duplicados (UID)")

    deduped_url = dedupe_by_url(cal)
    if deduped_url > 0:
        logger.info(f"\U0001f5d1\ufe0f  Removidos {deduped_url} eventos duplicados (URL)")

    deduped_matchup = dedupe_by_matchup(cal)
    if deduped_matchup > 0:
        logger.info(f"\U0001f5d1\ufe0f  Removidos {deduped_matchup} eventos duplicados por confronto")

    existing_uids = get_existing_uids(cal)

    cutoff = today - timedelta(days=DELETE_OLDER_THAN_DAYS)
    removed = prune_older_than(cal, cutoff)
    if removed > 0:
        logger.info(f"\U0001f5d1\ufe0f  Removidos {removed} eventos anteriores a {cutoff.strftime('%d/%m/%Y')}")

    total_added = 0

    try:
        for game_key, cfg in GAMES_CONFIG.items():
            if not should_run_game(game_key):
                config = get_run_config()

                # CS2: mostra proximo horario baseado na API
                if game_key == GameKey.CS2:
                    state = load_state()
                    last_run_str = state.get("last_run", {}).get(game_key)

                    if config["cs2_mode"] == "interval":
                        # Bright Data: mostra minutos restantes
                        if last_run_str:
                            try:
                                last_run = datetime.fromisoformat(last_run_str)
                                minutes_since = (now - last_run).total_seconds() / 60
                                minutes_remaining = max(0, config["cs2_interval_min"] - minutes_since)
                                logger.info(
                                    f"\u23ed\ufe0f  CS2 proxima execucao em {minutes_remaining:.0f} min "
                                    f"(a cada {config['cs2_interval_min']} min)"
                                )
                            except (ValueError, TypeError):
                                pass
                    else:
                        # Scrape.do: mostra proximo horario fixo
                        cs2_hours = config["cs2_hours"]
                        next_hours = [h for h in cs2_hours if h > now.hour]
                        if next_hours:
                            next_hour = next_hours[0]
                            next_run_date = today
                        else:
                            next_hour = cs2_hours[0]
                            next_run_date = today + timedelta(days=1)

                        logger.info(
                            f"\u23ed\ufe0f  CS2 proxima execucao: "
                            f"{next_hour:02d}:00 ({next_run_date.strftime('%d/%m/%Y')}) "
                            f"(horarios: {', '.join([f'{h:02d}:00' for h in cs2_hours])})"
                        )
                else:
                    # VAL/RL/LOL: mostra proximo horario
                    allowed_hours = config["val_rl_lol_hours"]
                    next_hours = [h for h in allowed_hours if h > now.hour]
                    if next_hours:
                        next_hour = next_hours[0]
                        next_run_date = today
                    else:
                        next_hour = allowed_hours[0]
                        next_run_date = today + timedelta(days=1)

                    logger.info(
                        f"\u23ed\ufe0f  {game_key.value} proxima execucao: "
                        f"{next_hour:02d}:00 ({next_run_date.strftime('%d/%m/%Y')}) "
                        f"(horarios: {', '.join([f'{h:02d}:00' for h in allowed_hours])})"
                    )
                continue

            if game_key == GameKey.CS2:
                target_days = get_cs2_target_days(today)
                days_str = ", ".join(d.strftime("%d/%m/%Y") for d in target_days)
                logger.info(
                    f"\U0001f4c5 {game_key.value} | LIMPANDO {days_str}"
                )
            else:
                target_days = [today]
                logger.info(f"\U0001f4c5 {game_key.value} | LIMPANDO {today.strftime('%d/%m/%Y')}")

            aggregated_stats = ScrapStats()
            all_new_events = []

            # CS2: fonte primaria Liquipedia (gratis, sem proxy).
            used_liquipedia = False
            if game_key == GameKey.CS2:
                try:
                    new_events, stats = scrape_liquipedia(game_key, cfg, existing_uids)
                    used_liquipedia = True

                    # Liquipedia e a fonte primaria: eventos de fallback com nomes/ordem
                    # diferentes escapam do dedup por confronto e ficariam duplicados.
                    removed_fallback = remove_events_by_prefix_except_source(
                        cal, cfg.prefix, SOURCE_MARKER_LIQUIPEDIA
                    )
                    if removed_fallback > 0:
                        logger.info(
                            f"\U0001f5d1\ufe0f  Removidos {removed_fallback} eventos CS2 de fonte fallback"
                        )

                    all_new_events.extend(new_events)
                    merge_stats(aggregated_stats, stats)

                    logger.info(
                        f"FONTE Liquipedia | ENCONTRADOS ( {stats.scripts_total} ) "
                        f"| NAO PERMITIDOS ( {stats.skipped_not_allowed} ) "
                        f"| TBD ( {stats.skipped_tbd} ) "
                        f"| ADICIONADOS ( {stats.added} )"
                    )
                except Exception as e:
                    logger.warning(
                        f"\u26a0\ufe0f  {game_key.value} | Liquipedia falhou "
                        f"({type(e).__name__}: {e}) - usando fallback tips.gg"
                    )

            # tips.gg: fonte primaria para VAL/RL/LOL e fallback de CS2.
            used_tips = False
            if not used_liquipedia:
                tips_stats = ScrapStats()
                tips_events = []
                for target_day in target_days:
                    new_events, stats = scrape_days_for_game(game_key, cfg, [target_day], existing_uids)
                    tips_events.extend(new_events)
                    merge_stats(tips_stats, stats)

                    prefix = "   " if len(target_days) > 1 else ""
                    logger.info(
                        f"{prefix}{target_day.strftime('%d/%m/%Y')} | ENCONTRADOS ( {stats.scripts_total} ) "
                        f"| NAO PERMITIDOS ( {stats.skipped_not_allowed} ) "
                        f"| ADICIONADOS ( {stats.added} )"
                    )

                if tips_stats.scripts_total > 0:
                    used_tips = True
                    all_new_events.extend(tips_events)
                    merge_stats(aggregated_stats, tips_stats)
                    logger.info(
                        f"FONTE tips.gg | ENCONTRADOS ( {tips_stats.scripts_total} ) "
                        f"| NAO PERMITIDOS ( {tips_stats.skipped_not_allowed} ) "
                        f"| ADICIONADOS ( {tips_stats.added} )"
                    )
                else:
                    logger.warning(
                        f"\u26a0\ufe0f  {game_key.value} | tips.gg sem dados "
                        f"- usando fallback egamersworld"
                    )

            # egamersworld: fallback final (CS2: Liquipedia -> tips.gg -> egamersworld).
            used_egamersworld = False
            egw_url = EGAMERSWORLD_GAMES.get(game_key)
            if egw_url and not used_liquipedia and not used_tips:
                try:
                    new_events, stats = scrape_egamersworld(
                        game_key, cfg, egw_url, existing_uids
                    )
                    used_egamersworld = True

                    all_new_events.extend(new_events)
                    merge_stats(aggregated_stats, stats)

                    logger.info(
                        f"FONTE egamersworld | ENCONTRADOS ( {stats.scripts_total} ) "
                        f"| NAO PERMITIDOS ( {stats.skipped_not_allowed} ) "
                        f"| INVALIDOS ( {stats.skipped_invalid} ) "
                        f"| ADICIONADOS ( {stats.added} )"
                    )
                except Exception as e:
                    logger.warning(
                        f"\u26a0\ufe0f  {game_key.value} | egamersworld falhou "
                        f"({type(e).__name__}: {e})"
                    )

            for ev in all_new_events:
                cal.add_component(ev)

            total_added += aggregated_stats.added

            if aggregated_stats.matches:
                matches_str = " | ".join(
                    [f"[{m.game}] {m.date} {m.teams} - {m.time}" for m in aggregated_stats.matches]
                )
                logger.info(
                    f"- JOGOS | {matches_str}"
                )

            logger.info("-" * 60)

            # Marca execucao
            if game_key == GameKey.CS2 or cfg.once_per_day:
                mark_game_as_run(game_key)

            logger.info("-" * 60)

        deduped_final = dedupe_by_uid(cal)
        if deduped_final > 0:
            logger.info(f"\U0001f5d1\ufe0f  Removidos {deduped_final} eventos duplicados (UID final)")

        deduped_url_final = dedupe_by_url(cal)
        if deduped_url_final > 0:
            logger.info(f"\U0001f5d1\ufe0f  Removidos {deduped_url_final} eventos duplicados (URL final)")

        deduped_matchup_final = dedupe_by_matchup(cal)
        if deduped_matchup_final > 0:
            logger.info(f"\U0001f5d1\ufe0f  Removidos {deduped_matchup_final} eventos duplicados por confronto (final)")

    except Exception as e:
        error_msg = f"{type(e).__name__}: {e}"
        logger.error(f"\u274c ERRO GERAL: {error_msg}")
        import traceback
        logger.error(f"Stack trace:\n{traceback.format_exc()}")
        return False

    auth_failures = get_auth_failures()
    if auth_failures:
        notify_auth_failure(auth_failures, logger)

    logger.info(f"\U0001f4be Salvando {CALENDAR_FILENAME}...")
    try:
        save_calendar(cal)
    except IOError as e:
        logger.error(str(e))
        return False

    logger.info(f"\u2705 Concluido | Total adicionados: {total_added}")

    execution_time = time.time() - start_time
    logger.info(f"\u23f1\ufe0f  Tempo de execucao: {execution_time:.2f}s")
    logger.info("=" * 60)
    return True


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
