from Bio import SeqIO
from Bio.Seq import Seq
from Bio.Blast import NCBIWWW, NCBIXML
from Bio.SeqRecord import SeqRecord
from typing import Dict, List, Optional, Any
import re
import io


class SequenceParser:
    @staticmethod
    def parse_fasta(sequence: str) -> List[Dict[str, Any]]:
        records = []
        for record in SeqIO.parse(io.StringIO(sequence), "fasta"):
            records.append({
                "id": record.id,
                "description": record.description,
                "sequence": str(record.seq),
                "length": len(record.seq)
            })
        return records

    @staticmethod
    def detect_sequence_type(sequence: str) -> str:
        seq = re.sub(r'>.*\n', '', sequence)
        seq = seq.replace('\n', '').replace(' ', '').upper()

        if not seq:
            return "unknown"

        valid_nucleotides = set('ATCGUN')
        valid_amino_acids = set('ACDEFGHIKLMNPQRSTVWY')

        nucleotide_count = sum(1 for c in seq if c in valid_nucleotides)
        amino_count = sum(1 for c in seq if c in valid_amino_acids)

        if nucleotide_count / len(seq) > 0.9:
            return "nucleotide"
        elif amino_count / len(seq) > 0.9:
            return "protein"
        return "unknown"


class BLASTAnalyzer:
    def __init__(self):
        self.blast_db = "nr"

    def search(self, sequence: str, program: str = "blastp", database: str = "nr") -> List[Dict[str, Any]]:
        results = []

        try:
            result_handle = NCBIWWW.qblast(
                program=program,
                database=database,
                sequence=sequence,
                expect=1e-10,
                hitlist_size=10
            )

            blast_records = NCBIXML.read(result_handle)

            for alignment in blast_records.alignments[:10]:
                for hsp in alignment.hsps:
                    results.append({
                        "hit_id": alignment.hit_id,
                        "hit_def": alignment.hit_def,
                        "identity": (hsp.identities / hsp.align_length) * 100 if hsp.align_length > 0 else 0,
                        "e_value": hsp.expect,
                        "query_start": hsp.query_start,
                        "query_end": hsp.query_end,
                        "subject_start": hsp.sbjct_start,
                        "subject_end": hsp.sbjct_end,
                        "gaps": hsp.gaps
                    })

            result_handle.close()

        except Exception as e:
            results.append({"error": str(e)})

        return results


class LocalBlastAnalyzer:
    def __init__(self, db_path: str = None):
        self.db_path = db_path

    def search(self, sequence: str, program: str = "blastp") -> List[Dict[str, Any]]:
        import subprocess

        if program == "blastn":
            program_cmd = "blastn"
        elif program == "blastp":
            program_cmd = "blastp"
        elif program == "blastx":
            program_cmd = "blastx"
        else:
            program_cmd = "blastp"

        results = []

        try:
            result = subprocess.run(
                [program_cmd, '-query', '-', '-db', self.db_path or 'nr',
                 '-outfmt', '6 qseqid sseqid pident length evalue stitle',
                 '-max_target_seqs', '10'],
                input=sequence.encode(),
                capture_output=True,
                timeout=60
            )

            for line in result.stdout.decode().strip().split('\n'):
                if line:
                    parts = line.split('\t')
                    if len(parts) >= 6:
                        results.append({
                            "query_id": parts[0],
                            "hit_id": parts[1],
                            "identity": float(parts[2]),
                            "length": int(parts[3]),
                            "e_value": float(parts[4]),
                            "description": parts[5]
                        })

        except FileNotFoundError:
            results.append({"error": "BLAST未安装或未在PATH中"})
        except Exception as e:
            results.append({"error": str(e)})

        return results


class HMMAnalyzer:
    def search(self, sequence: str, db: str = "pfam") -> List[Dict[str, Any]]:
        import subprocess

        results = []

        try:
            result = subprocess.run(
                ['hmmsearch', '--domtblout', '-', db, '-'],
                input=sequence.encode(),
                capture_output=True,
                timeout=120
            )

            for line in result.stdout.decode().split('\n'):
                if line and not line.startswith('#'):
                    parts = line.split()
                    if len(parts) >= 16:
                        results.append({
                            "domain_name": parts[0],
                            "accession": parts[1],
                            "e_value": float(parts[4]),
                            "score": float(5)
                        })

        except FileNotFoundError:
            results.append({"error": "HMMER未安装"})
        except Exception as e:
            results.append({"error": str(e)})

        return results


class GOEnricher:
    def __init__(self):
        self.go_obo_path = None

    def annotate(self, gene_ids: List[str]) -> Dict[str, Any]:
        annotations = {}

        for gene_id in gene_ids:
            annotations[gene_id] = {
                "GO_terms": [],
                "pathways": [],
                "function": "unknown"
            }

        return annotations

    def get_go_tree(self, go_term: str) -> List[str]:
        return []