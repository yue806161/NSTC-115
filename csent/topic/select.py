"""Mark which articles are credit-risk related (table topic_selection).

The paper's method (Source-LDA, its prior texts, topic count and cut-off)
is not confirmed yet, so `topic.method` in config.yaml is empty and this
stage refuses to guess. Two placeholder modes exist to exercise the rest
of the pipeline; their rows are labelled as placeholders:

    python -m csent.topic.select --placeholder-all          # every cleaned article
    python -m csent.topic.select --placeholder-ids ids.txt  # one id per line
"""
from __future__ import annotations

import logging
from pathlib import Path

from csent.config import base_parser, load_config, setup_logging
from csent.db import open_store

log = logging.getLogger("csent.topic.select")


def main() -> int:
    parser = base_parser(__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--placeholder-all", action="store_true", help="Select every cleaned article")
    mode.add_argument("--placeholder-ids", type=Path, help="Select the ids listed in this file")
    args = parser.parse_args()
    setup_logging()
    cfg = load_config(args.config)

    if not (args.placeholder_all or args.placeholder_ids):
        method = cfg["topic"].get("method")
        if not method:
            log.error(
                "topic.method is not set: the topic model awaits the paper's specification. "
                "Use --placeholder-all or --placeholder-ids to test later stages."
            )
            return 1
        raise NotImplementedError(f"topic method {method!r} is not implemented yet")

    store = open_store(cfg, args.write)
    try:
        cleaned = store.read("clean_tokens")
        if args.source != "all":
            cleaned = [r for r in cleaned if r["source"] == args.source]
        if args.placeholder_ids:
            wanted = {l.strip() for l in args.placeholder_ids.read_text(encoding="utf-8").splitlines() if l.strip()}
            method = f"placeholder:ids:{args.placeholder_ids.name}"
        else:
            wanted = None
            method = "placeholder:all"
        rows = [
            {
                "id": r["id"],
                "source": r["source"],
                "publication_date": r["publication_date"],
                "method": method,
                "score": None,
                "selected": int(wanted is None or r["id"] in wanted),
            }
            for r in cleaned
        ]
        store.upsert("topic_selection", rows)
    finally:
        store.close()
    log.info("%s: %d of %d articles selected", method, sum(r["selected"] for r in rows), len(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
