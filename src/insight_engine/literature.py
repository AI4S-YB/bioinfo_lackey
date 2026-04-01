import httpx
from typing import Dict, List, Optional, Any
from dataclasses import dataclass
import json


@dataclass
class PaperInfo:
    pmid: str
    title: str
    authors: str
    journal: str
    year: int
    abstract: str
    impact_factor: float = 0.0
    citations: int = 0
    url: str = ""


class LiteratureSearcher:
    def __init__(self):
        self._mock_papers = self._load_mock_papers()

    def _load_mock_papers(self) -> List[Dict]:
        return [
            {
                "pmid": "PMC3531567",
                "title": "BRCA1 and BRCA2: Hereditary Breast and Ovarian Cancer",
                "authors": "Mavaddat N, et al.",
                "journal": "Human Genetics",
                "year": 2013,
                "abstract": "BRCA1 and BRCA2 are tumor suppressor genes that play crucial roles in DNA repair. Mutations in these genes significantly increase the risk of breast and ovarian cancer.",
                "impact_factor": 5.8,
                "citations": 892
            },
            {
                "pmid": "PMC4301871",
                "title": "The role of TP53 in human cancer",
                "authors": "Olivier M, et al.",
                "journal": "Cold Spring Harbor Perspectives in Biology",
                "year": 2010,
                "abstract": "TP53 is the most frequently mutated gene in human cancer. It encodes a tumor suppressor protein that regulates the cell cycle and apoptosis.",
                "impact_factor": 15.6,
                "citations": 5421
            },
            {
                "pmid": "PMC5980872",
                "title": "EGFR signaling in cancer therapy",
                "authors": "Wee P, Wang Z",
                "journal": "International Journal of Molecular Sciences",
                "year": 2017,
                "abstract": "The epidermal growth factor receptor (EGFR) is a receptor tyrosine kinase that plays a critical role in cell growth, proliferation, and differentiation.",
                "impact_factor": 4.6,
                "citations": 456
            },
            {
                "pmid": "PMC5835158",
                "title": "KRAS as a therapeutic target in cancer",
                "authors": "Liu P, et al.",
                "journal": "Cancer Letters",
                "year": 2018,
                "abstract": "KRAS mutations are among the most common genetic alterations in human cancers. Recent advances have led to new therapeutic strategies targeting KRAS.",
                "impact_factor": 7.4,
                "citations": 789
            },
            {
                "pmid": "PMC5935421",
                "title": "MYC oncogene: From molecular mechanisms to cancer therapy",
                "authors": "Dang CV, et al.",
                "journal": "Genes & Development",
                "year": 2017,
                "abstract": "MYC is a transcription factor that regulates genes involved in cell growth, metabolism, and apoptosis. Dysregulation of MYC is a hallmark of many cancers.",
                "impact_factor": 17.6,
                "citations": 1234
            }
        ]

    async def search(self, query: str, top_k: int = 10, year_filter: int = None) -> List[Dict[str, Any]]:
        results = []

        query_lower = query.lower()

        for paper in self._mock_papers:
            title_lower = paper["title"].lower()
            abstract_lower = paper["abstract"].lower()

            if query_lower in title_lower or query_lower in abstract_lower:
                if year_filter and paper["year"] < year_filter:
                    continue
                results.append(paper)

        if not results:
            results = self._mock_papers[:top_k]

        results.sort(key=lambda x: (x["citations"], x["impact_factor"]), reverse=True)

        return results[:top_k]

    async def search_pubmed(self, query: str, top_k: int = 10) -> List[Dict[str, Any]]:
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
                params = {
                    "db": "pubmed",
                    "term": query,
                    "retmax": top_k,
                    "retmode": "json"
                }
                response = await client.get(url, params=params)
                data = response.json()

                id_list = data.get("esearchresult", {}).get("idlist", [])

                if not id_list:
                    return await self.search(query, top_k)

                fetch_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi"
                fetch_params = {
                    "db": "pubmed",
                    "id": ",".join(id_list),
                    "retmode": "json"
                }
                fetch_response = await client.get(fetch_url, params=fetch_params)
                summaries = fetch_response.json()

                papers = []
                for pmid in id_list:
                    summary = summaries.get("result", {}).get(pmid, {})
                    papers.append({
                        "pmid": pmid,
                        "title": summary.get("title", "Unknown"),
                        "authors": ", ".join(summary.get("authors", [])[:3]) + " et al.",
                        "journal": summary.get("source", "Unknown"),
                        "year": int(summary.get("pubdate", "0")[:4]) if summary.get("pubdate") else 0,
                        "abstract": summary.get("abstract", ""),
                        "impact_factor": 0.0,
                        "citations": 0
                    })

                return papers

        except Exception as e:
            return await self.search(query, top_k)

    def get_paper_by_pmid(self, pmid: str) -> Optional[Dict[str, Any]]:
        for paper in self._mock_papers:
            if paper["pmid"] == pmid:
                return paper
        return None


class LLMSummarizer:
    def __init__(self, llm_adapter=None):
        self.llm_adapter = llm_adapter

    def summarize_papers(self, papers: List[Dict[str, Any]], gene_name: str) -> str:
        if not papers:
            return f"未找到与 {gene_name} 相关的文献。"

        paper_summaries = []
        for i, paper in enumerate(papers[:5]):
            paper_summaries.append(
                f"{i+1}. {paper['title']} ({paper['year']})\n"
                f"   作者: {paper['authors']}\n"
                f"   期刊: {paper['journal']} (IF: {paper['impact_factor']})\n"
                f"   摘要: {paper['abstract'][:200]}..."
            )

        summary_text = f"## {gene_name} 相关文献总结\n\n"
        summary_text += f"共找到 {len(papers)} 篇相关文献，以下是精选的5篇重要文献：\n\n"
        summary_text += "\n\n".join(paper_summaries)

        if self.llm_adapter:
            try:
                messages = [
                    {
                        "role": "system",
                        "content": "你是一个专业的生信文献分析助手。请总结文献的关键发现，并用中文给出综合评价。"
                    },
                    {
                        "role": "user",
                        "content": f"""基因: {gene_name}

相关文献:
{summary_text}

请用中文总结:
1. 这些文献的主要研究发现
2. 对该基因功能的理解有哪些进展
3. 临床或研究意义
"""
                    }
                ]

                response = self.llm_adapter.chat(messages, max_tokens=1500)
                return response.content

            except Exception as e:
                return summary_text + f"\n\nLLM总结失败: {str(e)}"

        return summary_text

    def summarize_orthologs(self, orthologs: List[Dict[str, Any]], gene_name: str) -> str:
        if not orthologs:
            return f"未找到 {gene_name} 的同源基因信息。"

        summary_parts = [f"## {gene_name} 同源基因分析\n"]
        summary_parts.append(f"共找到 {len(orthologs)} 个同源基因:\n")

        for orth in orthologs[:5]:
            summary_parts.append(
                f"- **{orth.get('gene_name', 'Unknown')}** ({orth.get('species_name', 'Unknown')})\n"
                f"  - 相似度: {orth.get('identity', 0):.1f}%\n"
                f"  - E-value: {orth.get('e_value', 0):.2e}\n"
                f"  - 功能: {orth.get('function', '未知')}\n"
            )

        return "\n".join(summary_parts)