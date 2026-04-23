from __future__ import annotations

import argparse
from pathlib import Path

from mythos_core.runtime.pipeline import ingest_text
from mythos_core.runtime.session import MythosSession


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("path", help="File or directory to ingest")
    args = parser.parse_args()

    session = MythosSession()
    target = Path(args.path)
    if target.is_file():
        summary = ingest_text(session=session, text=target.read_text(encoding="utf-8"), source_name=str(target))
        print(summary)
        return

    for file_path in target.rglob("*"):
        if file_path.is_file() and file_path.suffix.lower() in {".txt", ".md", ".py", ".json"}:
            summary = ingest_text(session=session, text=file_path.read_text(encoding="utf-8"), source_name=str(file_path))
            print(summary)


if __name__ == "__main__":
    main()
