"""Persistent CSV catalog, readable by Excel with Italian regional settings."""
import csv
import os
from pathlib import Path
import tempfile
import threading

CATALOG_NAME = "catalogo.csv"
COLUMNS = ("Nome canale", "Titolo del video", "URL")
_lock = threading.Lock()


def _text_cell(value: str) -> str:
    # Titles are external text: never let Excel interpret them as formulas.
    if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n")):
        return "'" + value
    return value


def record_download(directory: Path, info: dict, url: str) -> Path:
    """Upsert one completed video; replace the CSV only once all data is written."""
    path = directory / CATALOG_NAME
    entry = {
        COLUMNS[0]: _text_cell(info.get("channel") or info.get("uploader") or "Canale"),
        COLUMNS[1]: _text_cell(info.get("title") or "Video"),
        COLUMNS[2]: url,
    }
    with _lock:
        rows = []
        if path.exists() and path.stat().st_size:
            with path.open("r", encoding="utf-8-sig", newline="") as source:
                reader = csv.DictReader(source, delimiter=";", strict=True)
                if reader.fieldnames != list(COLUMNS):
                    raise ValueError("Le colonne di catalogo.csv non sono quelle previste.")
                for row in reader:
                    if None in row or any(value is None for value in row.values()):
                        raise ValueError("catalogo.csv contiene una riga incompleta o non valida.")
                    if row["URL"] != url:
                        rows.append(row)
        rows.append(entry)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8-sig", newline="",
                                             prefix=".catalogo-", suffix=".tmp", dir=directory,
                                             delete=False) as output:
                temporary = Path(output.name)
                writer = csv.DictWriter(output, fieldnames=COLUMNS, delimiter=";")
                writer.writeheader()
                writer.writerows(rows)
                output.flush()
                os.fsync(output.fileno())
            temporary.replace(path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
    return path
