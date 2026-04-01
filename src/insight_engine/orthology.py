import json
import sqlite3
from pathlib import Path
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field


@dataclass
class OrthologInfo:
    gene_id: str
    gene_name: str
    species: str
    species_name: str
    identity: float
    e_value: float
    function: str = ""
    pathway: str = ""


class OrthologyDatabase:
    def __init__(self, db_path: str = "data/orthodb/orthologs.db"):
        self.db_path = db_path
        self._conn: Optional[sqlite3.Connection] = None
        self._mock_data = self._load_mock_data()

    def _load_mock_data(self) -> List[Dict]:
        return [
            {
                "gene_id": "BRCA1_HUMAN",
                "gene_name": "BRCA1",
                "species": "HUMAN",
                "species_name": "Homo sapiens",
                "identity": 100.0,
                "e_value": 0.0,
                "function": "DNA repair, breast cancer susceptibility",
                "pathway": "DNA damage response, homologous recombination"
            },
            {
                "gene_id": "BRCA1_MOUSE",
                "gene_name": "Brca1",
                "species": "MOUSE",
                "species_name": "Mus musculus",
                "identity": 85.7,
                "e_value": 1e-180,
                "function": "DNA repair, tumor suppressor",
                "pathway": "DNA damage response"
            },
            {
                "gene_id": "BRCA1_RAT",
                "gene_name": "Brca1",
                "species": "RAT",
                "species_name": "Rattus norvegicus",
                "identity": 84.2,
                "e_value": 1e-175,
                "function": "DNA repair",
                "pathway": "DNA damage response"
            },
            {
                "gene_id": "TP53_HUMAN",
                "gene_name": "TP53",
                "species": "HUMAN",
                "species_name": "Homo sapiens",
                "identity": 100.0,
                "e_value": 0.0,
                "function": "Tumor suppressor, cell cycle regulation",
                "pathway": "p53 signaling pathway, apoptosis"
            },
            {
                "gene_id": "EGFR_HUMAN",
                "gene_name": "EGFR",
                "species": "HUMAN",
                "species_name": "Homo sapiens",
                "identity": 100.0,
                "e_value": 0.0,
                "function": "Cell growth, proliferation",
                "pathway": "MAPK signaling, PI3K-Akt signaling"
            },
            {
                "gene_id": "EGFR_MOUSE",
                "gene_name": "Egfr",
                "species": "MOUSE",
                "species_name": "Mus musculus",
                "identity": 88.3,
                "e_value": 1e-200,
                "function": "Cell growth factor receptor",
                "pathway": "MAPK signaling"
            },
            {
                "gene_id": "KRAS_HUMAN",
                "gene_name": "KRAS",
                "species": "HUMAN",
                "species_name": "Homo sapiens",
                "identity": 100.0,
                "e_value": 0.0,
                "function": "GTPase, cell signaling",
                "pathway": "MAPK signaling, Ras signaling"
            },
            {
                "gene_id": "MYC_HUMAN",
                "gene_name": "MYC",
                "species": "HUMAN",
                "species_name": "Homo sapiens",
                "identity": 100.0,
                "e_value": 0.0,
                "function": "Transcription factor, cell proliferation",
                "pathway": "Cell cycle, apoptosis"
            }
        ]

    def connect(self):
        if Path(self.db_path).exists():
            self._conn = sqlite3.connect(self.db_path)
            return True
        return False

    def find_orthologs(self, gene_name: str, species: str = "all", top_k: int = 10) -> List[OrthologInfo]:
        results = []

        gene_upper = gene_name.upper()

        for mock in self._mock_data:
            if gene_upper in mock["gene_name"].upper() or gene_upper in mock["gene_id"].upper():
                if species == "all" or mock["species"] == species.upper():
                    results.append(OrthologInfo(**mock))

        if not results and species == "all":
            for mock in self._mock_data[:top_k]:
                results.append(OrthologInfo(**mock))

        results.sort(key=lambda x: x.identity, reverse=True)

        return results[:top_k]

    def get_gene_info(self, gene_name: str) -> Optional[Dict[str, Any]]:
        gene_upper = gene_name.upper()

        for mock in self._mock_data:
            if gene_upper in mock["gene_name"].upper():
                return mock

        return None

    def get_pathways(self, gene_name: str) -> List[str]:
        gene_info = self.get_gene_info(gene_name)
        if gene_info and gene_info.get("pathway"):
            return [gene_info["pathway"]]
        return []

    def close(self):
        if self._conn:
            self._conn.close()
            self._conn = None