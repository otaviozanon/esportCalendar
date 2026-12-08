"""
Remove todos os eventos de um jogo do calendario.

Uso: python scripts/deletes/delete_events.py cs2|valorant|lol|rl
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "core"))

from calendar_manager import CalendarManager
from config import GameKey
from generate_ics import GAMES_CONFIG
from logger import setup_logger

GAME_KEYS = {
    "cs2": GameKey.CS2,
    "valorant": GameKey.VAL,
    "lol": GameKey.LOL,
    "rl": GameKey.RL,
}


def main(game: str) -> bool:
    logger = setup_logger(f"delete_{game}")

    # Prefixo vem do GAMES_CONFIG para nao divergir do que o scraper grava.
    prefix = GAMES_CONFIG[GAME_KEYS[game]].prefix.strip()
    if not prefix:
        # startswith("") casaria com todos os eventos e apagaria o calendario inteiro.
        logger.error("\u274c Prefixo vazio em GAMES_CONFIG - abortando.")
        return False

    logger.info("=" * 60)
    logger.info(f"\U0001f680 INICIANDO LIMPEZA DE EVENTOS {game.upper()}")
    logger.info("=" * 60)

    cm = CalendarManager()
    logger.info(f"\U0001f50d Procurando eventos com prefixo '{prefix}'...")

    removed = cm.remove_events_by_prefix(prefix)

    if removed > 0:
        logger.info(f"\U0001f5d1\ufe0f  REMOVIDOS: {removed} eventos")
        if cm.save():
            logger.info("\U0001f4be Calendario atualizado com sucesso.")
        else:
            logger.error("\u274c Falha ao salvar o calendario.")
            return False
    else:
        logger.info(f"\u2139\ufe0f  Nenhum evento '{prefix}' encontrado.")

    logger.info("=" * 60)
    logger.info("\u2705 CONCLUIDO")
    logger.info("=" * 60)
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Remove eventos de um jogo do calendar.ics")
    parser.add_argument("game", choices=sorted(GAME_KEYS), help="jogo a limpar")
    args = parser.parse_args()

    sys.exit(0 if main(args.game) else 1)
