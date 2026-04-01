from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field

from .tools.sequence_analysis import SequenceParser, BLASTAnalyzer, LocalBlastAnalyzer
from ..interface.llm_adapter import BaseLLMAdapter, LLMResponse


@dataclass
class AnalysisResult:
    gene_id: str = ""
    gene_name: str = ""
    sequence: str = ""
    sequence_type: str = ""
    length: int = 0
    homologs: List[Dict] = field(default_factory=list)
    domains: List[Dict] = field(default_factory=list)
    go_terms: List[Dict] = field(default_factory=list)
    pathways: List[Dict] = field(default_factory=list)
    blast_results: List[Dict] = field(default_factory=list)
    summary: str = ""


class BioAnalyzer:
    def __init__(self):
        self.sequence_parser = SequenceParser()
        self.blast_analyzer = BLASTAnalyzer()
        self.local_blast = LocalBlastAnalyzer()
        self.llm_adapter: Optional[BaseLLMAdapter] = None
        self._analysis_history: List[AnalysisResult] = []

    def set_llm_adapter(self, adapter: BaseLLMAdapter):
        self.llm_adapter = adapter

    def analyze(self, data_type: str, sequence: str, objective: str) -> Dict[str, Any]:
        result = AnalysisResult()

        if data_type in ["fasta", "nucleotide", "protein"]:
            records = self.sequence_parser.parse_fasta(sequence)
            if records:
                record = records[0]
                result.gene_id = record["id"]
                result.sequence = record["sequence"]
                result.length = record["length"]

                seq_type = self.sequence_parser.detect_sequence_type(sequence)
                result.sequence_type = seq_type

                blast_program = "blastn" if seq_type == "nucleotide" else "blastp"

                blast_results = self.blast_analyzer.search(result.sequence, program=blast_program)
                result.blast_results = blast_results

                if self.llm_adapter:
                    result.summary = self._generate_summary_with_llm(result, objective)
                else:
                    result.summary = self._generate_summary_basic(result)

        elif data_type == "fastq":
            result.summary = "FASTQ分析功能开发中..."

        elif data_type == "vcf":
            result.summary = "VCF分析功能开发中..."

        else:
            result.summary = f"不支持的数据类型: {data_type}"

        self._analysis_history.append(result)

        return self._result_to_dict(result)

    def _generate_summary_with_llm(self, result: AnalysisResult, objective: str) -> str:
        if not self.llm_adapter:
            return self._generate_summary_basic(result)

        messages = [
            {
                "role": "system",
                "content": "你是一个专业的生信分析助手。请根据分析结果，用中文总结关键发现。"
            },
            {
                "role": "user",
                "content": f"""分析目标: {objective}

分析结果:
- 基因ID: {result.gene_id}
- 序列类型: {result.sequence_type}
- 序列长度: {result.length} bp
- BLAST结果: {len(result.blast_results)} 个同源匹配

请用中文总结:
1. 主要发现
2. 同源基因信息
3. 功能和通路注释
4. 对用户的建议
"""
            }
        ]

        try:
            response = self.llm_adapter.chat(messages, max_tokens=1000)
            return response.content
        except Exception as e:
            return f"LLM总结失败: {str(e)}\n\n" + self._generate_summary_basic(result)

    def _generate_summary_basic(self, result: AnalysisResult) -> str:
        summary_parts = []

        summary_parts.append(f"基因ID: {result.gene_id or '未知'}")
        summary_parts.append(f"序列类型: {result.sequence_type or '未知'}")
        summary_parts.append(f"序列长度: {result.length} bp" if result.length else "")

        if result.blast_results:
            summary_parts.append(f"\n发现 {len(result.blast_results)} 个同源基因:")
            for i, blast in enumerate(result.blast_results[:5]):
                if "error" not in blast:
                    summary_parts.append(
                        f"  {i+1}. {blast.get('hit_def', 'Unknown')[:60]} "
                        f"(相似度: {blast.get('identity', 0):.1f}%, E-value: {blast.get('e_value', 0):.2e})"
                    )

        return "\n".join(summary_parts)

    def _result_to_dict(self, result: AnalysisResult) -> Dict[str, Any]:
        return {
            "gene_id": result.gene_id,
            "gene_name": result.gene_name or result.gene_id,
            "sequence_type": result.sequence_type,
            "length": result.length,
            "sequence": result.sequence[:100] + "..." if len(result.sequence) > 100 else result.sequence,
            "homologs": result.blast_results[:10],
            "domains": result.domains,
            "go_terms": result.go_terms,
            "pathways": result.pathways,
            "summary": result.summary
        }

    def get_history(self) -> List[Dict[str, Any]]:
        return [self._result_to_dict(r) for r in self._analysis_history]