"""
Probe do Scrapling (usa rede): testa se o Scrapling consegue buscar egamersworld e
tips.gg sem API paga, e compara o parser dele com o BS4 na Liquipedia.
Nao faz parte do pipeline; requer: pip install "scrapling[fetchers]" + navegador.

Uso: python scripts/probes/scrapling_probe.py [--mode fetcher|stealth|all]
"""

import argparse
import json
import os
import sys
import time
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))

from bs4 import BeautifulSoup
from scrapling.fetchers import Fetcher, StealthySession
from scrapling.parser import Selector

from scraper import fetch_liquipedia_page, parse_egamersworld_matches, parse_liquipedia_matches

TODAY = date.today().strftime("%d-%m-%Y")
TARGETS = [
    ("egw-cs2", "https://pt.egamersworld.com/counterstrike/matches/upcoming-matches"),
    ("egw-val", "https://pt.egamersworld.com/valorant/matches/upcoming-matches"),
    ("egw-lol", "https://pt.egamersworld.com/lol/matches/upcoming-matches"),
    ("egw-rl", "https://pt.egamersworld.com/rocketleague/matches/upcoming-matches"),
    ("tips-cs2", f"https://tips.gg/csgo/matches/{TODAY}/"),
    ("tips-val", f"https://tips.gg/valorant/matches/{TODAY}/"),
    ("tips-lol", f"https://tips.gg/lol/matches/{TODAY}/"),
    ("tips-rl", f"https://tips.gg/rl/matches/{TODAY}/"),
]

_lines = []


def report(line: str = "") -> None:
    print(line)
    _lines.append(line)


def count_tips_events(html: str) -> int:
    total = 0
    for node in Selector(html).css('script[type="application/ld+json"]::text').getall():
        try:
            data = json.loads(node)
        except json.JSONDecodeError:
            continue
        items = data if isinstance(data, list) else [data]
        total += sum(1 for i in items if isinstance(i, dict) and i.get("@type") == "SportsEvent")
    return total


def describe(name: str, status, html: str, secs: float) -> str:
    if name.startswith("egw"):
        result = f"{len(parse_egamersworld_matches(html))} partidas (RSC)"
    else:
        result = f"{count_tips_events(html)} SportsEvent (JSON-LD)"
    if "cf-chl" in html or "Just a moment" in html:
        result += " [challenge]"
    return f"| {name} | {status} | {len(html)} | {secs:.1f} | {result} |"


def run_targets(label: str, fetch) -> None:
    report(f"\n### {label}\n")
    report("| alvo | status | bytes | seg | resultado |")
    report("|---|---|---|---|---|")
    for name, url in TARGETS:
        t0 = time.time()
        try:
            status, html = fetch(url)
        except Exception as e:
            report(f"| {name} | ERR | 0 | {time.time() - t0:.1f} | {type(e).__name__}: {str(e)[:90]} |")
            continue
        report(describe(name, status, html, time.time() - t0))


def probe_fetcher() -> None:
    def fetch(url):
        page = Fetcher.get(url, impersonate="chrome", stealthy_headers=True, timeout=30)
        return page.status, page.html_content

    run_targets("Fetcher (HTTP, impersonate=chrome)", fetch)


def probe_stealth() -> None:
    t0 = time.time()
    with StealthySession(headless=True, solve_cloudflare=True, timeout=90000) as session:
        report(f"\nAbertura do navegador: {time.time() - t0:.1f}s")

        def fetch(url):
            page = session.fetch(url)
            return page.status, page.html_content

        run_targets("StealthySession (navegador, solve_cloudflare)", fetch)
    report(f"\nTempo total stealth: {time.time() - t0:.1f}s")


def probe_parser() -> None:
    html = fetch_liquipedia_page()
    bs4_ts = {m["timestamp"] for m in parse_liquipedia_matches(html)}

    t0 = time.time()
    for _ in range(20):
        BeautifulSoup(html, "lxml").select(".match-ticker-card")
    bs4_ms = (time.time() - t0) / 20 * 1000

    t0 = time.time()
    for _ in range(20):
        cards = Selector(html).css(".match-ticker-card")
    sel_ms = (time.time() - t0) / 20 * 1000

    sel_ts = {int(c.attrib["data-match-timestamp"]) for c in cards if c.attrib.get("data-match-timestamp")}
    report("\n### Parser (Liquipedia)\n")
    report(f"- Horarios: BS4={len(bs4_ts)} | Scrapling={len(sel_ts)} | iguais={sel_ts == bs4_ts}")
    report(f"- Parse medio: BS4 {bs4_ms:.1f} ms | Scrapling {sel_ms:.1f} ms | HTML {len(html)} bytes")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["fetcher", "stealth", "all"], default="all")
    mode = parser.parse_args().mode

    report("## Scrapling probe")
    if mode in ("fetcher", "all"):
        probe_fetcher()
    if mode in ("stealth", "all"):
        probe_stealth()
    probe_parser()

    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write("\n".join(_lines) + "\n")


if __name__ == "__main__":
    main()
