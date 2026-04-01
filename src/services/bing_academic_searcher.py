import os
import random
import time
import re
import httpx
from typing import Dict, List, Any, Optional
from datetime import datetime
from bs4 import BeautifulSoup


class BingAcademicArticle:
    def __init__(self, title="", authors=None, journal="", year=0,
                 abstract="", url="", cited_count=0, pmid="", doi=""):
        self.title = title
        self.authors = authors or []
        self.journal = journal
        self.year = year
        self.abstract = abstract
        self.url = url
        self.cited_count = cited_count
        self.pmid = pmid
        self.doi = doi

    def to_dict(self) -> Dict:
        return {
            "title": self.title,
            "authors": self.authors,
            "journal": self.journal,
            "year": self.year,
            "abstract": self.abstract,
            "url": self.url,
            "cited_count": self.cited_count,
            "pmid": self.pmid,
            "doi": self.doi
        }

    def citation(self) -> str:
        authors_str = ", ".join(self.authors[:3]) if len(self.authors) > 3 else ", ".join(self.authors)
        if len(self.authors) > 3:
            authors_str += ", et al."
        return f"{authors_str}. {self.title}. {self.journal}. {self.year}."


class BingAcademicSearcher:
    BASE_URL = "https://cn.bing.com/academic/search"

    USER_AGENTS = [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0",
    ]

    def __init__(self):
        self.session = httpx.Client(timeout=30)

    def _get_headers(self) -> Dict:
        return {
            'User-Agent': random.choice(self.USER_AGENTS),
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.5',
            'Connection': 'keep-alive',
        }

    def search(self, query: str, max_results: int = 50) -> List[BingAcademicArticle]:
        articles = []
        max_pages = (max_results // 10) + 2

        for page in range(max_pages):
            offset = page * 10
            try:
                time.sleep(random.uniform(2, 4))

                params = {
                    'q': query,
                    'first': str(offset),
                    'FORM': 'PERE'
                }

                response = self.session.get(self.BASE_URL, params=params, headers=self._get_headers())

                if response.status_code != 200:
                    break

                page_articles = self._parse_html(response.text)
                if not page_articles:
                    break

                articles.extend(page_articles)

                if len(articles) >= max_results:
                    break

            except Exception as e:
                print(f"Bing search page {page} failed: {e}")
                continue

        return articles[:max_results]

    def _parse_html(self, html_content: str) -> List[BingAcademicArticle]:
        articles = []

        try:
            soup = BeautifulSoup(html_content, 'html.parser')

            for item in soup.find_all('li', class_='b_algo'):
                try:
                    title_elem = item.find('a', href=True)
                    if not title_elem:
                        continue

                    title = title_elem.get_text(strip=True)
                    url = title_elem.get('href', '')

                    snippet_elem = item.find('p')
                    abstract = snippet_elem.get_text(strip=True) if snippet_elem else ""

                    authors = []
                    year = 0
                    journal = ""

                    meta_divs = item.find_all('div')
                    for div in meta_divs:
                        text = div.get_text(strip=True)
                        if 'Authors:' in text:
                            author_match = re.search(r'Authors:\s*(.+?)(?:\||$)', text)
                            if author_match:
                                authors = [a.strip() for a in author_match.group(1).split(',')]
                        elif re.search(r'\d{4}', text):
                            year_match = re.search(r'(19|20)\d{2}', text)
                            if year_match:
                                year = int(year_match.group())

                    if title and len(title) > 5:
                        articles.append(BingAcademicArticle(
                            title=title,
                            authors=authors,
                            journal=journal,
                            year=year,
                            abstract=abstract,
                            url=url
                        ))

                except Exception as e:
                    continue

        except Exception as e:
            print(f"Bing HTML parsing error: {e}")

        return articles


class AcademicSearchAggregator:
    def __init__(self):
        from src.services.pubmed_searcher import PubMedSearcher
        self.pubmed = PubMedSearcher()
        self.bing = BingAcademicSearcher()

    def search(self, query: str, max_results: int = 30) -> Dict[str, Any]:
        all_articles = []
        sources = {}

        pubmed_articles = self.pubmed.search_and_fetch(query, max_results=max_results // 2)
        if pubmed_articles:
            all_articles.extend(pubmed_articles)
            sources['pubmed'] = len(pubmed_articles)

        time.sleep(2)

        bing_articles = self.bing.search(query, max_results=max_results // 2)
        if bing_articles:
            existing_titles = {a.title.lower() for a in all_articles}
            for ba in bing_articles:
                if ba.title.lower() not in existing_titles:
                    all_articles.append(ba)
            sources['bing'] = len(bing_articles)

        return {
            'articles': all_articles,
            'total': len(all_articles),
            'sources': sources
        }


def generate_multi_source_literature_review(
    subject_name: str,
    search_type: str = "pathway",
    llm_adapter=None
) -> Dict[str, Any]:
    from src.services.pubmed_searcher import LiteratureReviewGenerator

    generator = LiteratureReviewGenerator(llm_adapter)
    is_gene = (search_type == "gene")

    time_periods = [
        ("1900-1999", "Early History (1900-1999)"),
        ("2000-2009", "2000s (2000-2009)"),
        ("2010-2019", "2010s (2010-2019)"),
        ("2020-2026", "2020s (2020-2026)")
    ]

    all_articles = []
    timeline_data = []

    aggregator = AcademicSearchAggregator()

    for period, label in time_periods:
        is_chinese = any('\u4e00' <= c <= '\u9fff' for c in subject_name)

        if is_chinese and search_type == "pathway":
            fallback_map = {
                "萜类": "terpenoid OR terpene",
                "合成": "synthase OR biosynthesis",
                "生物合成": "biosynthesis",
                "代谢": "metabolism",
                "通路": "pathway",
            }
            english_parts = []
            for cn, en in fallback_map.items():
                if cn in subject_name:
                    english_parts.append(f"({en})")

            if english_parts:
                query = ' OR '.join(english_parts)
            else:
                query = subject_name
        else:
            query = subject_name

        result = aggregator.search(f"{query} {period}", max_results=30)
        articles = result['articles']

        all_articles.extend(articles)

        timeline_data.append({
            "period": label,
            "date_range": period,
            "article_count": len(articles),
            "sources": result.get('sources', {}),
            "sample_articles": [
                {
                    "title": getattr(a, 'title', a.get('title', ''))[:80],
                    "authors": getattr(a, 'authors', a.get('authors', []))[:3],
                    "journal": getattr(a, 'journal', a.get('journal', '')),
                    "year": getattr(a, 'year', a.get('year', 0))
                }
                for a in articles[:5]
            ]
        })

        time.sleep(1.5)

    final_review = generator.generate_review_from_articles(all_articles, subject_name, is_gene)

    return {
        "subject_name": subject_name,
        "search_type": search_type,
        "total_articles": len(all_articles),
        "timeline": timeline_data,
        "final_review": final_review,
        "generated_at": datetime.now().isoformat()
    }


if __name__ == "__main__":
    print("Testing multi-source search for 萜类合成酶...")

    aggregator = AcademicSearchAggregator()

    print("\n=== Testing Bing Academic ===")
    bing_articles = aggregator.bing.search("terpenoid synthase", max_results=5)
    print(f"Bing found {len(bing_articles)} articles")

    print("\n=== Testing PubMed ===")
    pubmed_articles = aggregator.pubmed.search_and_fetch("terpenoid synthase", max_results=5)
    print(f"PubMed found {len(pubmed_articles)} articles")

    print("\n✅ Test completed")