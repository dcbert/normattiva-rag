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
        output_dir: Optional[Path] = None
    ) -> Path:
        """
        Download a full collection as ZIP containing AKN XML files.
        Returns path to the downloaded ZIP.
        """
        if output_dir is None:
            output_dir = Path(os.getenv("RAW_DATA_DIR", "./data/raw"))
        output_dir.mkdir(parents=True, exist_ok=True)

        # Example endpoint pattern from documentation & italia-corpus-script
        url = (
            f"{self.base_url}/bff-opendata/v1/api/v1/collections/download/"
            f"collection-preconfezionata?collection={collection_id}&formato={formato}&formatoRichiesta={tipo}"
        )

        print(f"Downloading collection '{collection_id}' ({formato}/{tipo})...")
        resp = self.session.get(url, stream=True, timeout=(30, 300))
        resp.raise_for_status()

        zip_path = output_dir / f"{collection_id}_{formato}_{tipo}.zip"
        total_size = int(resp.headers.get('content-length', 0))

        with open(zip_path, "wb") as f, tqdm(
            total=total_size, unit="B", unit_scale=True, desc=collection_id
        ) as pbar:
            for chunk in resp.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)
                    pbar.update(len(chunk))

        print(f"Downloaded to {zip_path}")
        return zip_path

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
    for c in collections[:5]:  # Show first few
        print(f"  - {c.get('id') or c.get('nome') or c}")
