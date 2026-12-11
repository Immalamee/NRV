import json
import logging
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


def write_object(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def append_record(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(value, ensure_ascii=False) + "\n")


def read_object(path: Path) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, RecursionError):
        logger.debug("Не удалось прочитать %s", path, exc_info=True)
        return None
    if isinstance(value, dict):
        return value
    logger.debug("Ожидался объект JSON в %s", path)
    return None


def records(lines: Iterable[str]) -> Iterator[dict[str, Any]]:
    for line in lines:
        try:
            item = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if isinstance(item, dict):
            yield item


def latest_records(path: Path, key: str) -> dict[str, dict[str, Any]]:
    latest = {}
    if not path.exists():
        return latest
    for item in records(path.read_text(encoding="utf-8").splitlines()):
        identifier = str(item.get(key) or "")
        if identifier:
            latest[identifier] = item
    return latest
