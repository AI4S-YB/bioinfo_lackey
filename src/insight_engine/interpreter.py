from typing import Dict, List, Optional, Any
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..interface.llm_adapter import BaseLLMAdapter

from .orthology import OrthologyDatabase, OrthologInfo
from .literature import LiteratureSearcher, LLMSummarizer


class InsightEngine:
    def __init__(self):
        self.orthology_db = OrthologyDatabase()
        self.literature_searcher = LiteratureSearcher()
        self.llm_summarizer = LLMSummarizer()
        self.llm_adapter = None
        self._interpretation_history: List[Dict] = []

    def set_llm_adapter(self, adapter: "BaseLLMAdapter"):
        self.llm_adapter = adapter
        self.llm_summarizer.llm_adapter = adapter

    def interpret(self, analysis_result: Dict[str, Any]) -> Dict[str, Any]:
        gene_name = analysis_result.get("gene_name", "")
        if not gene_name:
            gene_name = analysis_result.get("gene_id", "Unknown")

        gene_name = gene_name.split()[0]

        homologs = analysis_result.get("homologs", [])
        if homologs and isinstance(homologs[0], dict):
            if "hit_def" in homologs[0]:
                top_hit = homologs[0]["hit_def"]
                if " " in top_hit:
                    potential_gene = top_hit.split()[0]
                    if len(potential_gene) < 30:
                        gene_name = potential_gene

        orthologs = self._find_orthologs(gene_name)

        papers = self._search_literature(gene_name)

        summary = self._generate_summary(gene_name, orthologs, papers, analysis_result)

        interpretation = {
            "gene_name": gene_name,
            "orthologs": [self._ortholog_to_dict(o) for o in orthologs],
            "papers": papers[:10],
            "summary": summary,
            "pathways": self._get_pathways(gene_name)
        }

        self._interpretation_history.append(interpretation)

        return interpretation

    def _find_orthologs(self, gene_name: str, top_k: int = 10) -> List[OrthologInfo]:
        return self.orthology_db.find_orthologs(gene_name, species="all", top_k=top_k)

    async def _search_literature_async(self, gene_name: str, top_k: int = 10) -> List[Dict[str, Any]]:
        search_query = f"{gene_name} gene function mechanism"
        papers = await self.literature_searcher.search(search_query, top_k=top_k)
        return papers

    def _search_literature(self, gene_name: str, top_k: int = 10) -> List[Dict[str, Any]]:
        import asyncio
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                import concurrent.futures
                with concurrent.futures.ThreadPoolExecutor() as executor:
                    future = executor.submit(
                        asyncio.run,
                        self._search_literature_async(gene_name, top_k)
                    )
                    return future.result(timeout=30)
            else:
                return asyncio.run(self._search_literature_async(gene_name, top_k))
        except Exception:
            return []

    def _generate_summary(
        self,
        gene_name: str,
        orthologs: List[OrthologInfo],
        papers: List[Dict[str, Any]],
        analysis_result: Dict[str, Any]
    ) -> str:
        summary_parts = []

        summary_parts.append(f"# {gene_name} 综合解读报告\n")

        summary_parts.append("## 1. 同源基因分析\n")
        if orthologs:
            summary_parts.append(f"在数据库中找到 {len(orthologs)} 个同源基因，主要包括:\n")
            for orth in orthologs[:3]:
                summary_parts.append(
                    f"- **{orth.gene_name}** ({orth.species_name}): "
                    f"相似度 {orth.identity:.1f}%, 功能: {orth.function}\n"
                )
        else:
            summary_parts.append("未找到同源基因信息。\n")

        summary_parts.append("\n## 2. 文献调研\n")
        if papers:
            summary_parts.append(f"发现 {len(papers)} 篇相关文献，关键文献包括:\n")
            for i, paper in enumerate(papers[:3]):
                summary_parts.append(
                    f"- {paper['title']} ({paper['year']})\n"
                )
        else:
            summary_parts.append("未找到相关文献。\n")

        summary_parts.append("\n## 3. 功能通路\n")
        pathways = self._get_pathways(gene_name)
        if pathways:
            summary_parts.append("相关通路: " + ", ".join(pathways) + "\n")
        else:
            summary_parts.append("暂无通路信息。\n")

        summary_parts.append("\n## 4. 总结\n")
        pathway_str = pathways[0] if pathways else '细胞基本生物学过程'
        function_str = orthologs[0].function if orthologs else '多个生物学过程'
        summary_parts.append(
            f"{gene_name}是一个重要的基因，"
            f"其同源基因在多个物种中保守，主要参与{pathway_str}。\n"
            f"相关研究主要集中在{function_str}领域。\n"
        )

        if self.llm_adapter:
            try:
                messages = [
                    {
                        "role": "system",
                        "content": "你是一个专业的生信分析助手。请根据同源基因和文献信息，用中文给出简洁的基因功能总结和生物学意义分析。"
                    },
                    {
                        "role": "user",
                        "content": f"""基因名称: {gene_name}

同源基因信息:
{chr(10).join([f'- {o.gene_name} ({o.species_name}): {o.function}' for o in orthologs[:5]]) if orthologs else '无同源基因信息'}

相关文献数量: {len(papers)}

请用200字以内总结该基因的功能和研究意义。
"""
                    }
                ]

                response = self.llm_adapter.chat(messages, max_tokens=500)
                summary_parts.append("\n## 5. AI专家解读\n")
                summary_parts.append(response.content)
            except Exception:
                pass

        return "".join(summary_parts)

    def _ortholog_to_dict(self, orth: OrthologInfo) -> Dict[str, Any]:
        return {
            "gene_id": orth.gene_id,
            "gene_name": orth.gene_name,
            "species": orth.species,
            "species_name": orth.species_name,
            "identity": orth.identity,
            "e_value": orth.e_value,
            "function": orth.function,
            "pathway": orth.pathway
        }

    def _get_pathways(self, gene_name: str) -> List[str]:
        return self.orthology_db.get_pathways(gene_name)

    def get_history(self) -> List[Dict[str, Any]]:
        return self._interpretation_history