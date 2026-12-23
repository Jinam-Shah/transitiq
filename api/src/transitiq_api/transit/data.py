"""Keeps the MBTA schedule loaded and fresh, in a background thread (D-037).

On start the API uses `gtfs_zip` if given (tests, offline), else downloads the MBTA feed into
`gtfs_dir` when it is missing or more than a day old, rebuilds the compact arrays when the
feed is newer than them, and loads them. Until that finishes (a minute on a laptop) journey
requests get a 503 saying so; requests after a day trigger the next refresh while the old
timetable keeps answering.
"""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path

import httpx

from transitiq_api.transit.gtfs import FORMAT, Timetable, build
from transitiq_api.transit.raptor import Network
from transitiq_api.transit.stops import StopIndex

log = logging.getLogger(__name__)
MAX_AGE = 24 * 3600


def _stale(folder: Path) -> bool:
    """A build written by an older version of build() (missing fields): redo it."""
    try:
        with (folder / "timetable.json").open("r", encoding="utf-8") as f:
            head = f.read(64)
        return f'"format": {FORMAT}' not in head
    except OSError:
        return True


class TransitData:
    def __init__(self, folder: Path, url: str | None, zip_path: Path | None = None):
        self.folder = folder
        self.url = url
        self.zip_path = zip_path
        self.tt: Timetable | None = None
        self.places: StopIndex | None = None
        self.net: Network | None = None
        self.error: str | None = None
        self.loaded_at = 0.0
        self._loading = False
        self._lock = threading.Lock()
        self._build = threading.Lock()  # one load at a time, even when asked twice
        self._thread: threading.Thread | None = None

    @property
    def ready(self) -> bool:
        return self.tt is not None

    def ensure(self) -> None:
        """Start a (re)load in the background if none is running and the data is old."""
        with self._lock:
            if self._loading or (self.tt is not None and time.time() - self.loaded_at < MAX_AGE):
                return
            if self.tt is None and self.url is None and self.zip_path is None:
                return
            self._loading = True
            self._thread = threading.Thread(target=self._load, name="gtfs-load", daemon=True)
            self._thread.start()

    def load_now(self) -> None:
        """Load in this thread (or wait for the background load already running)."""
        with self._lock:
            running = self._thread if self._loading else None
            if running is None:
                self._loading = True
        if running is not None:
            running.join()
        else:
            self._load()

    def _load(self) -> None:
        with self._build:
            self._load_locked()

    def _load_locked(self) -> None:
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            source = self.zip_path or self.folder / "MBTA_GTFS.zip"
            if self.zip_path is None and (
                not source.exists() or time.time() - source.stat().st_mtime > MAX_AGE
            ):
                tmp = source.with_suffix(".part")
                with httpx.stream("GET", self.url, timeout=120, follow_redirects=True) as r:
                    r.raise_for_status()
                    with tmp.open("wb") as f:
                        for chunk in r.iter_bytes(1 << 20):
                            f.write(chunk)
                tmp.replace(source)
                log.info("downloaded the MBTA schedule (%d MB)", source.stat().st_size >> 20)
            out = self.folder / "compact"
            npz = out / "timetable.npz"
            if not npz.exists() or npz.stat().st_mtime < source.stat().st_mtime or _stale(out):
                log.info("building the timetable: %s", build(source, out))
            tt = Timetable(out)
            net = Network(tt)
            places = StopIndex(tt)
            self.tt, self.net, self.places, self.error = tt, net, places, None
            self.loaded_at = time.time()
            log.info("timetable ready: %d stops, %d trips", len(tt.stop_id), len(tt.trip_id))
        except Exception as exc:  # keep serving the old timetable, if any
            self.error = f"{type(exc).__name__}: {exc}"
            log.exception("timetable load failed")
        finally:
            with self._lock:
                self._loading = False
