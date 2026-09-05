"""CLI entry point: parses arguments and calls into crawl.actions."""
import argparse
import asyncio
import json
import sys
from pathlib import Path

from crawl import actions


def main():
    parser = argparse.ArgumentParser(description="bpc-fetch crawler CLI")
    parser.add_argument("--compact", action="store_true", help="Minimal JSON output")
    sub = parser.add_subparsers(dest="command")

    _common = argparse.ArgumentParser(add_help=False)
    _common.add_argument("--compact", action="store_true")
    _common.add_argument("--sites-js", type=Path, default=None)
    _common.add_argument(
        "-c", "--category", type=str, default=None,
        help=(
            "Free-text label for saved rows. For the 'sites' command, one of the "
            "canonical codes in config/site_categories.json (see `crawler categories`) "
            "additionally targets discovery at that category's section on each site."
        ),
    )

    _compact_only = argparse.ArgumentParser(add_help=False)
    _compact_only.add_argument("--compact", action="store_true")

    p_fetch = sub.add_parser("fetch", help="Fetch a single article", parents=[_common])
    p_fetch.add_argument("url")
    p_fetch.add_argument("-o", "--out-dir", type=Path, default=Path("."))
    p_fetch.add_argument("-i", "--incremental", action="store_true")

    p_batch = sub.add_parser("batch", help="Fetch multiple articles", parents=[_common])
    p_batch.add_argument("urls", nargs="*", help="URLs to fetch")
    p_batch.add_argument("-f", "--file", type=Path, default=None, help="File with URLs (one per line)")
    p_batch.add_argument("-o", "--out-dir", type=Path, default=Path("./articles"))
    p_batch.add_argument("-n", "--concurrency", type=int, default=5)

    p_disc = sub.add_parser("discover", help="Discover recent articles from a site", parents=[_compact_only])
    p_disc.add_argument("domain")
    p_disc.add_argument("-d", "--since", type=str, default="7d")
    p_disc.add_argument("-l", "--limit", type=int, default=20)
    p_disc.add_argument(
        "-c", "--category", type=str, default=None,
        help="Canonical category code (see `crawler categories`) to target a specific section",
    )
    p_disc.add_argument("--sites-js", type=Path, default=None)

    sub.add_parser(
        "categories", help="List the canonical category taxonomy and per-site mappings",
        parents=[_compact_only],
    )

    p_cs = sub.add_parser("sites", help="Discover + batch fetch from specific sites", parents=[_common])
    p_cs.add_argument("sites", nargs="+", help="Domains, e.g. ft.com wsj.com")
    p_cs.add_argument("-d", "--since", type=str, default="7d")
    p_cs.add_argument("-l", "--limit", type=int, default=20)
    p_cs.add_argument("-o", "--out-dir", type=Path, default=Path("./articles"))
    p_cs.add_argument("-n", "--concurrency", type=int, default=3)
    p_cs.add_argument("-p", "--progress", action="store_true")

    p_csearch = sub.add_parser("search", help="Keyword search across sites + batch fetch", parents=[_common])
    p_csearch.add_argument("query")
    p_csearch.add_argument("-s", "--site", type=str, default=None, help="Restrict search to one domain")
    p_csearch.add_argument("-d", "--since", type=str, default=None)
    p_csearch.add_argument("-l", "--limit", type=int, default=20)
    p_csearch.add_argument("-o", "--out-dir", type=Path, default=Path("./articles"))
    p_csearch.add_argument("-n", "--concurrency", type=int, default=3)
    p_csearch.add_argument("-p", "--progress", action="store_true")

    sub.add_parser("install-browser", help="Install Playwright Chromium", parents=[_compact_only])

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        sys.exit(1)

    try:
        if args.command == "install-browser":
            result = actions.install_browser()
        elif args.command == "categories":
            result = actions.list_categories()
        else:
            result = asyncio.run(_dispatch(args))
    except KeyboardInterrupt:
        sys.exit(130)
    except Exception as e:
        print(json.dumps({"ok": False, "error": str(e)}))
        sys.exit(1)

    print(json.dumps(result, ensure_ascii=False, indent=None if args.compact else 2))
    if not result.get("ok", True):
        sys.exit(1)


async def _dispatch(args) -> dict:
    if args.command == "fetch":
        return await actions.fetch(
            args.url,
            out_dir=args.out_dir,
            incremental=args.incremental,
            sites_js=args.sites_js,
            category=args.category,
        )
    if args.command == "batch":
        return await actions.batch(
            args.urls,
            file=args.file,
            out_dir=args.out_dir,
            concurrency=args.concurrency,
            sites_js=args.sites_js,
            category=args.category,
        )
    if args.command == "discover":
        return await actions.discover(
            args.domain, since=args.since, limit=args.limit, category=args.category,
            sites_js=args.sites_js,
        )
    if args.command == "sites":
        return await actions.crawl_sites(
            args.sites,
            since=args.since,
            limit=args.limit,
            out_dir=args.out_dir,
            concurrency=args.concurrency,
            progress=args.progress,
            sites_js=args.sites_js,
            category=args.category,
        )
    if args.command == "search":
        return await actions.crawl_search(
            args.query,
            site=args.site,
            since=args.since,
            limit=args.limit,
            out_dir=args.out_dir,
            concurrency=args.concurrency,
            progress=args.progress,
            sites_js=args.sites_js,
            category=args.category,
        )
    return {"ok": False, "error": f"unknown command: {args.command}"}


if __name__ == "__main__":
    main()
