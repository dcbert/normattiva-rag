"""Client for Normattiva OpenData API (dati.normattiva.it / api.normattiva.it).

Based on the official OpenData endpoints and the excellent work in italia-corpus-script.
"""

import json
import os
import random
import re
import threading
import time
import requests
from contextlib import contextmanager
from pathlib import Path
from requests.adapters import HTTPAdapter
from typing import Iterator, List, Dict, Optional, Tuple
import zipfile
import tempfile
from tqdm import tqdm

from .paths import collection_slug


_api_rate_lock = threading.Lock()
_last_api_request_at = 0.0


def _throttle_api_request() -> None:
    """Serialize dettaglio-atto calls enough to avoid connection resets under load."""
    min_interval = float(os.getenv("NORMATTIVA_API_MIN_INTERVAL", "0.25"))
    global _last_api_request_at
    with _api_rate_lock:
        now = time.monotonic()
        wait = min_interval - (now - _last_api_request_at)
        if wait > 0:
            time.sleep(wait)
        _last_api_request_at = time.monotonic()


def _is_retryable_api_error(
    exc: Exception,
    response: Optional[requests.Response] = None,
) -> bool:
    if isinstance(
        exc,
        (
            requests.exceptions.ConnectionError,
            requests.exceptions.Timeout,
            requests.exceptions.ChunkedEncodingError,
        ),
    ):
        return True
    if response is not None and response.status_code in (429, 500, 502, 503, 504):
        return True
    if isinstance(exc, requests.exceptions.HTTPError) and response is not None:
        return response.status_code in (429, 500, 502, 503, 504)
    return False


def _retry_backoff_seconds(attempt: int) -> float:
    base = min(60.0, 2.0 ** attempt)
    return base + random.uniform(0.0, 1.0)


DOWNLOAD_HEADERS = {
    "Accept": "application/zip,application/octet-stream,*/*",
    "Accept-Language": "it-IT,it;q=0.9,en-US;q=0.8,en;q=0.7",
    "Referer": "https://www.normattiva.it/",
}


def collection_zip_path(
    collection_id: str,
    formato: str = "AKN",
    tipo: str = "V",
    output_dir: Optional[Path] = None,
) -> Path:
    """Canonical path for a cached collection ZIP."""
    if output_dir is None:
        output_dir = Path(os.getenv("RAW_DATA_DIR", "./data/raw"))
    safe_name = collection_slug(collection_id)
    return output_dir / f"{safe_name}_{formato}_{tipo}.zip"


def is_valid_zip(zip_path: Path) -> bool:
    """Return True if path exists and looks like a non-empty ZIP archive."""
    if not zip_path.exists() or zip_path.stat().st_size == 0:
        return False
    with open(zip_path, "rb") as f:
        return f.read(2) == b"PK"


class NormattivaClient:
    def __init__(self, base_url: Optional[str] = None):
        self.base_url = base_url or os.getenv(
            "NORMATTIVA_API_BASE",
            "https://api.normattiva.it/t/normattiva.api"
        )
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "normattiva-rag/0.1 (https://github.com/dcbert/normattiva-rag)"
        })
        pool_size = max(1, min(int(os.getenv("NORMATTIVA_API_POOL_SIZE", "4")), 8))
        adapter = HTTPAdapter(pool_connections=pool_size, pool_maxsize=pool_size)
        self.session.mount("https://", adapter)
        self.session.mount("http://", adapter)

    def list_predefined_collections(self) -> List[Dict]:
        """Get list of predefined collections (the 23 categories)."""
        url = f"{self.base_url}/bff-opendata/v1/api/v1/collections/collection-predefinite"
        resp = self.session.get(url, timeout=30)
        resp.raise_for_status()
        return resp.json()

    def download_collection(
        self,
        collection_id: str,
        formato: str = "AKN",
        tipo: str = "V",   # V=vigente, O=originale, M=multivigente
        output_dir: Optional[Path] = None,
        *,
        update: bool = False,
    ) -> Path:
        """
        Download a full collection as ZIP containing AKN XML files.
        Reuses an existing valid ZIP unless update=True.
        """
        if output_dir is None:
            output_dir = Path(os.getenv("RAW_DATA_DIR", "./data/raw"))
        output_dir.mkdir(parents=True, exist_ok=True)

        zip_path = collection_zip_path(collection_id, formato, tipo, output_dir)
        if not update and is_valid_zip(zip_path):
            print(f"Using cached ZIP for '{collection_id}': {zip_path}")
            return zip_path

        url = (
            f"{self.base_url}/bff-opendata/v1/api/v1/collections/download/"
            "collection-preconfezionata"
        )
        params = {
            "nome": collection_id,
            "formato": formato,
            "formatoRichiesta": tipo,
        }

        print(f"Downloading collection '{collection_id}' ({formato}/{tipo})...")
        with self.session.get(
            url,
            params=params,
            headers=DOWNLOAD_HEADERS,
            stream=True,
            timeout=(30, 300),
            allow_redirects=True,
        ) as resp:
            resp.raise_for_status()
            total_size = int(resp.headers.get("content-length", 0) or 0)

            with open(zip_path, "wb") as f, tqdm(
                total=total_size, unit="B", unit_scale=True, desc=collection_id
            ) as pbar:
                for chunk in resp.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
                        pbar.update(len(chunk))

        with open(zip_path, "rb") as f:
            header = f.read(2)
        if zip_path.stat().st_size == 0 or header != b"PK":
            zip_path.unlink(missing_ok=True)
            raise RuntimeError(
                f"Download for '{collection_id}' did not return a valid ZIP file. "
                "The Normattiva API may be temporarily unavailable."
            )

        print(f"Downloaded to {zip_path}")
        return zip_path

    def count_akn_xml_members(self, zip_path: Path) -> int:
        with zipfile.ZipFile(zip_path, "r") as z:
            return sum(1 for member in z.namelist() if member.endswith(".xml"))

    @staticmethod
    def _akn_xml_member_names(z: zipfile.ZipFile) -> List[str]:
        return [member for member in z.namelist() if member.endswith(".xml")]

    @contextmanager
    def open_akn_zip(
        self, zip_path: Path
    ) -> Iterator[Tuple[zipfile.ZipFile, List[str]]]:
        """Open a collection ZIP once and expose its AKN XML member list."""
        with zipfile.ZipFile(zip_path, "r") as z:
            yield z, self._akn_xml_member_names(z)

    def iter_akn_xml_members(self, zip_path: Path):
        """Yield (member_name, raw_bytes) for each AKN XML inside a collection ZIP."""
        with self.open_akn_zip(zip_path) as (z, members):
            for member in members:
                yield member, z.read(member)

    def _atto_cache_path(
        self,
        codice_redazionale: str,
        data_gu: str,
        formato_richiesta: str,
    ) -> Path:
        cache_dir = Path(os.getenv("DATA_DIR", "./data")) / "cache" / "atto_detail"
        cache_dir.mkdir(parents=True, exist_ok=True)
        safe_code = re.sub(r"[^A-Za-z0-9]+", "_", codice_redazionale)
        return cache_dir / f"{safe_code}_{data_gu}_{formato_richiesta}.json"

    def fetch_dettaglio_atto(
        self,
        codice_redazionale: str,
        data_gu: str,
        formato_richiesta: str = "V",
        *,
        use_cache: bool = True,
        max_retries: int = 6,
    ) -> Dict:
        """Fetch full act HTML via Normattiva API (used when ZIP XML is truncated)."""
        cache_path = self._atto_cache_path(codice_redazionale, data_gu, formato_richiesta)
        if use_cache and cache_path.exists():
            return json.loads(cache_path.read_text(encoding="utf-8"))

        url = f"{self.base_url}/bff-opendata/v1/api/v1/atto/dettaglio-atto"
        payload = {
            "codiceRedazionale": codice_redazionale,
            "dataGU": data_gu,
            "formatoRichiesta": formato_richiesta,
        }

        last_error: Optional[Exception] = None
        last_response: Optional[requests.Response] = None
        for attempt in range(max_retries):
            _throttle_api_request()
            try:
                resp = self.session.post(url, json=payload, timeout=(15, 90))
                last_response = resp
                if resp.status_code in (429, 500, 502, 503, 504):
                    raise requests.exceptions.HTTPError(
                        f"HTTP {resp.status_code} from dettaglio-atto",
                        response=resp,
                    )
                resp.raise_for_status()
                body = resp.json()
                atto = (body.get("data") or {}).get("atto")
                if not atto:
                    raise RuntimeError(
                        f"No act detail returned for {codice_redazionale} ({data_gu})"
                    )
                if use_cache:
                    cache_path.write_text(
                        json.dumps(atto, ensure_ascii=False),
                        encoding="utf-8",
                    )
                return atto
            except Exception as exc:
                last_error = exc
                if attempt + 1 < max_retries and _is_retryable_api_error(
                    exc, last_response
                ):
                    time.sleep(_retry_backoff_seconds(attempt))
                    continue
                break

        detail = f"{type(last_error).__name__}: {last_error}" if last_error else "unknown"
        if last_response is not None:
            detail = f"{detail} (HTTP {last_response.status_code})"
        raise RuntimeError(
            f"API fetch failed for {codice_redazionale} ({data_gu}) "
            f"after {max_retries} tries: {detail}"
        ) from last_error

    def extract_akn_files(self, zip_path: Path, extract_to: Optional[Path] = None) -> List[Path]:
        """Extract AKN XML files from the downloaded ZIP."""
        if extract_to is None:
            extract_to = Path(tempfile.mkdtemp(prefix="normattiva_akn_"))
        extract_to.mkdir(parents=True, exist_ok=True)

        xml_files = []
        with zipfile.ZipFile(zip_path, "r") as z:
            for member in z.namelist():
                if member.endswith(".xml"):
                    z.extract(member, extract_to)
                    xml_files.append(extract_to / member)
        return xml_files


if __name__ == "__main__":
    client = NormattivaClient()
    collections = client.list_predefined_collections()
    print("Available predefined collections:")
    for c in collections[:5]:
        print(f"  - {c.get('id') or c.get('nome') or c}")