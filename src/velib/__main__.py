"""Interface en ligne de commande : python -m velib <commande>."""

from __future__ import annotations

import argparse
import json
import logging
import sys

from velib.collect import collect_all, collect_feed, load_file
from velib.config import FEEDS, get_settings
from velib.extract import FeedFormatError
from velib.load import connect, ensure_schema


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="velib", description="Collecte des flux GBFS Vélib' Métropole")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init-db", help="crée le schéma raw et la table des flux bruts")
    p_collect = sub.add_parser("collect", help="lit les flux en ligne et les charge")
    p_collect.add_argument("--feed", choices=FEEDS, help="un seul flux (par défaut : tous)")
    p_file = sub.add_parser("load-file", help="charge un fichier JSON local")
    p_file.add_argument("feed", choices=FEEDS)
    p_file.add_argument("path")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s : %(message)s")
    settings = get_settings()
    try:
        if args.command == "init-db":
            with connect(settings.dsn) as conn:
                ensure_schema(conn)
            print("schéma raw prêt")
            return 0
        if args.command == "collect":
            results = [collect_feed(args.feed, settings)] if args.feed else collect_all(settings)
        else:
            results = [load_file(args.feed, args.path, settings)]
    except FeedFormatError as exc:
        print(f"flux rejeté : {exc}", file=sys.stderr)
        return 2
    print(json.dumps([r.as_dict() for r in results], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
