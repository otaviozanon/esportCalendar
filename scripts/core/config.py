"""
Configuracoes centrais, modelos de dados e logica de filtragem de times.
"""

import json
import os
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, Set, List


# ==================== CONSTANTES ====================

CALENDAR_FILENAME = "calendar.ics"
STATE_FILE = "scripts/data/state.json"

BR_TZ_NAME = "America/Sao_Paulo"
DELETE_OLDER_THAN_DAYS = 7

SOURCE_MARKER = "X-SETT-SOURCE:TIPSGG"
TIPS_URL_HINT = "https://tips.gg/matches/"

# Egamersworld (fonte primaria)
SOURCE_MARKER_EGAMERSWORLD = "X-SETT-SOURCE:EGAMERSWORLD"
EGAMERSWORLD_URL_HINT = "egamersworld.com"
EGAMERSWORLD_BASE_URL = "https://pt.egamersworld.com"
# Numero de tentativas de fetch e espera entre elas quando o payload vem vazio.
EGAMERSWORLD_FETCH_ATTEMPTS = 3
EGAMERSWORLD_RETRY_DELAY = 3

# Liquipedia (fonte primaria CS2, sem API paga)
# api.php nao fica atras do challenge do Cloudflare (so as paginas HTML ficam).
LIQUIPEDIA_CS2_API = "https://liquipedia.net/counterstrike/api.php"
LIQUIPEDIA_CS2_PAGE = "Liquipedia:Matches"
# Os termos da Liquipedia exigem User-Agent com contato real.
LIQUIPEDIA_USER_AGENT = os.getenv(
    "LIQUIPEDIA_USER_AGENT",
    "EsportCalendar/1.0 (https://github.com/otaviozanon/esportCalendar)",
)
SOURCE_MARKER_LIQUIPEDIA = "X-SETT-SOURCE:LIQUIPEDIA"
LIQUIPEDIA_URL_HINT = "liquipedia.net"
# Retry em 429 (rate limit do endpoint da Liquipedia, comum em IP compartilhado do CI).
LIQUIPEDIA_FETCH_ATTEMPTS = 3
LIQUIPEDIA_RETRY_DELAY = 5

# ==================== APIs DE SCRAPING ====================

# Scrape.do (Fallback)
SCRAPE_DO_API_KEY = os.getenv("SCRAPE_DO_API_KEY", "")
SCRAPE_DO_URL = "https://api.scrape.do/"
# Pais do proxy usado no render (codigo ISO 3166-1 alpha-2). Fixa o fuso do
# navegador/geolocalizacao para que o egamersworld renderize horarios de forma
# deterministica (UTC-2) em vez de variar com o proxy rotativo.
SCRAPE_DO_GEO_CODE = "br"

# Bright Data (Primario)
BRIGHT_DATA_API_KEY = os.getenv("BRIGHT_DATA_API_KEY", "")
BRIGHT_DATA_URL = "https://api.brightdata.com/request"
BRIGHT_DATA_ZONE = "sport_calendar"

# Configuracoes de retry
MAX_RETRIES = 1  # Reduzido de 3 para 1 (economiza requisicoes)
RETRY_BACKOFF = 1.5

# Configuracoes de eventos ICS
EVENT_DURATION_HOURS = 2
ALARM_MINUTES_BEFORE = 15

# Configuracoes de frequencia (dependem da API ativa)
# egamersworld usa Scrape.do (1k req/mes): CS2 no maximo 1x a cada 60min.
# Teto teorico: 24 (CS2) + 6 (VAL/RL/LOL em 6h/18h) = 30 req/dia = ~900/mes.
# Na pratica o cron do GitHub roda bem menos, entao sobra folga para retries.
CS2_RUN_INTERVAL_MINUTES_BRIGHTDATA = 60
VAL_RL_LOL_RUN_HOURS_BRIGHTDATA = [6, 18]

# Scrape.do (fallback): CS2 3x/dia, outros 1x/dia
CS2_RUN_HOURS_SCRAPEDO = [6, 12, 18]
VAL_RL_LOL_RUN_HOURS_SCRAPEDO = [6]


# ==================== MODELOS ====================

class GameKey(str, Enum):
    CS2 = "CS2"
    VAL = "VAL"
    RL = "RL"
    LOL = "LOL"


@dataclass
class GameConfig:
    prefix: str
    base_path: str
    once_per_day: bool
    teams: Set[str]
    exclusions: Set[str]

    def __post_init__(self):
        self.teams_norm = {self._normalize(t) for t in self.teams}
        self.exclusions_norm = {self._normalize(t) for t in self.exclusions}

    @staticmethod
    def _normalize(name: str) -> str:
        return (name or "").lower().strip()


@dataclass
class ScrapedMatch:
    teams: str
    time: str
    date: str = ""
    game: str = ""


@dataclass
class ScrapStats:
    scripts_total: int = 0
    added: int = 0
    skipped_tbd: int = 0
    skipped_past: int = 0
    skipped_not_allowed: int = 0
    skipped_invalid: int = 0
    matches: List[ScrapedMatch] = field(default_factory=list)


# ==================== TIMES ====================
# Fonte unica: scripts/data/teams.json. Edite la, nao aqui.
# "cs2"/"valorant"/"rocket"/"lol" sao os times seguidos; "cs2_exclusions" remove
# variantes (academy/feminino) que casariam com o nome do time principal.

TEAMS_FILE = os.path.normpath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "teams.json")
)
_REQUIRED_TEAM_KEYS = ("cs2", "valorant", "rocket", "lol")


def _load_teams() -> Dict[str, Set[str]]:
    """Le teams.json. Levanta RuntimeError se o arquivo estiver ausente ou malformado."""
    try:
        with open(TEAMS_FILE, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        raise RuntimeError(f"Falha ao ler {TEAMS_FILE}: {e}")

    missing = [key for key in _REQUIRED_TEAM_KEYS if key not in data]
    if missing:
        raise RuntimeError(f"{TEAMS_FILE}: chaves ausentes {missing}")

    for key, teams in data.items():
        if not isinstance(teams, list) or not all(
            isinstance(team, str) and team.strip() for team in teams
        ):
            raise RuntimeError(f"{TEAMS_FILE}: '{key}' deve ser lista de nomes nao vazios")

    return {key: set(teams) for key, teams in data.items()}


_TEAMS_CONFIG = _load_teams()

CS2_TEAMS = _TEAMS_CONFIG["cs2"]
CS2_EXCLUSIONS = _TEAMS_CONFIG.get("cs2_exclusions", set())
VALORANT_TEAMS = _TEAMS_CONFIG["valorant"]
ROCKET_LEAGUE_TEAMS = _TEAMS_CONFIG["rocket"]
LOL_TEAMS = _TEAMS_CONFIG["lol"]


# ==================== FILTROS ====================

from functools import lru_cache

@lru_cache(maxsize=512)
def normalize_team(name: str) -> str:
    """Normaliza nome do time: lowercase + strip para comparacao case-insensitive."""
    return (name or "").lower().strip()


def is_team_allowed(team_raw: str, cfg: GameConfig) -> bool:
    """Time permitido se esta na whitelist e nao esta nas exclusoes do jogo."""
    normalized = normalize_team(team_raw)
    return normalized in cfg.teams_norm and normalized not in cfg.exclusions_norm


def match_has_allowed_team(team1_raw: str, team2_raw: str, cfg: GameConfig) -> bool:
    """Partida valida se pelo menos um dos times eh permitido."""
    return is_team_allowed(team1_raw, cfg) or is_team_allowed(team2_raw, cfg)
