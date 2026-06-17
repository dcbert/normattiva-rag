"""Client for Normattiva OpenData API (dati.normattiva.it / api.normattiva.it).

Based on the official OpenData endpoints and the excellent work in italia-corpus-script.
"""

import os
import requests
from pathlib import Path
from typing import List, Dict, Optional
import zipfile
import tempfile
from tqdm import tqdm

from .paths import collection_slug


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

    def iter_akn_xml_members(self, zip_path: Path):
        """Yield (member_name, raw_bytes) for each AKN XML inside a collection ZIP."""
        with zipfile.ZipFile(zip_path, "r") as z:
            for member in z.namelist():
                if member.endswith(".xml"):
                    yield member, z.read(member)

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