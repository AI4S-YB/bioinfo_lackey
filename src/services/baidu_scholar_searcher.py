import os
import random
import time
import json
import httpx
from typing import Dict, List, Any, Optional
from datetime import datetime
from bs4 import BeautifulSoup


class BaiduScholarArticle:
    def __init__(self, title="", authors=None, journal="", year=0,
                 abstract="", url="", cited_count=0, keywords=None, doi=""):
        self.title = title
        self.authors = authors or []
        self.journal = journal
        self.year = year
        self.abstract = abstract
        self.url = url
        self.cited_count = cited_count
        self.keywords = keywords or []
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
            "keywords": self.keywords,
            "doi": self.doi
        }

    def citation(self) -> str:
        authors_str = ", ".join(self.authors[:3]) if len(self.authors) > 3 else ", ".join(self.authors)
        if len(self.authors) > 3:
            authors_str += ", et al."
        return f"{authors_str}. {self.title}. {self.journal}. {self.year}."


class BaiduScholarSearcher:
    BASE_URL = "http://xueshu.baidu.com/s"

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
            'Host': 'xueshu.baidu.com',
            'Referer': 'http://xueshu.baidu.com'
        }

    def search(self, query: str, max_results: int = 50) -> List[BaiduScholarArticle]:
        articles = []
        max_pages = (max_results // 10) + 1

        for page in range(max_pages):
            start = page * 10
            try:
                time.sleep(random.uniform(2, 4))

                params = {'wd': query, 'pn': str(start)}
                response = self.session.get(self.BASE_URL, params=params, headers=self._get_headers())

                if response.status_code != 200:
                    continue

                page_articles = self._parse_html(response.text)
                if not page_articles:
                    break

                articles.extend(page_articles)

                if len(articles) >= max_results:
                    break

            except Exception as e:
                print(f"Search page {page} failed: {e}")
                continue

        return articles[:max_results]

    def _parse_html(self, html_content: str) -> List[BaiduScholarArticle]:
        articles = []

        try:
            soup = BeautifulSoup(html_content, 'html.parser')

            for item in soup.find_all('div', class_='result sc_default_result xpath-log'):
                try:
                    title_elem = item.find('a', attrs={"data-click": "{'button_tp':'title'}"})
                    if not title_elem:
                        continue

                    title = "".join(list(title_elem.stripped_strings))
                    url = title_elem.get('href', '')

                    abstract_elem = item.find('div', class_='c_abstract')
                    abstract = ""
                    if abstract_elem:
                        abstract = "".join(list(abstract_elem.stripped_strings))
                        if abstract.endswith('...'):
                            abstract = abstract[:-3]

                    author_elems = item.find_all('a', attrs={"data-click": "{'button_tp':'author'}"})
                    authors = [a.string for a in author_elems if a.string]

                    source_div = item.find('div', class_='sc_allversion')
                    journal = ""
                    year = 0
                    if source_div:
                        source_spans = source_div.find_all('span', class_='v_item_span')
                        for span in source_spans:
                            source_a = span.find('a', class_='v_source')
                            if source_a:
                                journal = source_a.get('title', '')
                                break

                    cited_elem = item.find('a', attrs={"data-click": "{'button_tp':'sc_cited'}"})
                    cited_count = 0
                    if cited_elem and cited_elem.string:
                        try:
                            cited_count = int(cited_elem.string.strip())
                        except:
                            pass

                    keyword_elems = item.find_all('a', attrs={"data-click": "{'button_tp':'sc_search'}"})
                    keywords = [k.string for k in keyword_elems if k.string]

                    year = self._extract_year(abstract, journal)

                    if title:
                        articles.append(BaiduScholarArticle(
                            title=title,
                            authors=authors,
                            journal=journal,
                            year=year,
                            abstract=abstract,
                            url=url,
                            cited_count=cited_count,
                            keywords=keywords
                        ))

                except Exception as e:
                    continue

        except Exception as e:
            print(f"HTML parsing error: {e}")

        return articles

    def _extract_year(self, text: str, journal: str) -> int:
        import re
        combined = f"{text} {journal}"
        years = re.findall(r'(19|20)\d{2}', combined)
        if years:
            try:
                return int(max(years, key=int))
            except:
                return 0
        return 0


class BaiduScholarLiteratureReviewGenerator:
    def __init__(self, llm_adapter=None):
        self.searcher = BaiduScholarSearcher()
        self.llm_adapter = llm_adapter

    def search_chinese_literature(self, keyword: str, time_period: str = None) -> List[BaiduScholarArticle]:
        query = keyword
        if time_period:
            query = f"{keyword} {time_period}"

        articles = self.searcher.search(query, max_results=30)
        return articles

    def generate_review_from_articles(
        self,
        articles: List[BaiduScholarArticle],
        subject_name: str,
        is_gene: bool = True
    ) -> str:
        if not articles:
            return "未找到相关文献"

        if not self.llm_adapter:
            citations = "\n".join([f"- {a.title[:60]}... ({a.year})" for a in articles[:10]])
            return f"找到 {len(articles)} 篇相关文献:\n{citations}"

        literature_text = "\n\n".join([
            f"文献 {i+1}:\n标题: {a.title}\n作者: {', '.join(a.authors[:5])}\n期刊: {a.journal}, {a.year}\n摘要: {a.abstract[:300]}..."
            for i, a in enumerate(articles[:10])
        ])

        if is_gene:
            prompt = f"""Based on the following Chinese literature about gene {subject_name}, please write a comprehensive literature review in Chinese.

Literature:
{literature_text}

Please write a well-structured review in Chinese including:
1. Gene Function and Research Progress
2. Clinical Significance and Applications
3. Summary and Perspectives

Important requirements:
- Write entirely in Chinese
- Reference specific literature by title
- Be detailed and informative, about 800-1000 characters
- Synthesize information from multiple papers
"""
        else:
            prompt = f"""Based on the following Chinese literature about pathway {subject_name}, please write a comprehensive pathway review in Chinese.

Literature:
{literature_text}

Please write a well-structured review in Chinese including:
1. Pathway Discovery and Components
2. Mechanism and Biological Functions
3. Clinical Relevance and Applications
4. Summary and Future Directions

Important requirements:
- Write entirely in Chinese
- Reference specific literature by title
- Be detailed and informative, about 800-1000 characters
- Synthesize information from multiple papers
"""

        messages = [{"role": "user", "content": prompt}]
        response = self.llm_adapter.chat(messages)

        return response.content if response else "综述生成失败"


def generate_baidu_literature_review(
    subject_name: str,
    search_type: str = "pathway",
    llm_adapter=None
) -> Dict[str, Any]:
    generator = BaiduScholarLiteratureReviewGenerator(llm_adapter)
    is_gene = (search_type == "gene")

    time_periods = [
        ("1900-1999", "Early History"),
        ("2000-2009", "2000s"),
        ("2010-2019", "2010s"),
        ("2020-2026", "2020s")
    ]

    all_articles = []
    timeline_data = []

    for period, label in time_periods:
        articles = generator.search_chinese_literature(subject_name, period)
        all_articles.extend(articles)

        timeline_data.append({
            "period": f"{label} ({period})",
            "date_range": period,
            "article_count": len(articles),
            "sample_articles": [
                {
                    "title": a.title[:80],
                    "authors": a.authors[:3],
                    "journal": a.journal,
                    "year": a.year
                }
                for a in articles[:5]
            ]
        })

    final_review = generator.generate_review_from_articles(all_articles, subject_name, is_gene)

    return {
        "subject_name": subject_name,
        "search_type": search_type,
        "total_articles": len(all_articles),
        "timeline": timeline_data,
        "final_review": final_review,
        "all_articles": [a.to_dict() for a in all_articles],
        "generated_at": datetime.now().isoformat()
    }


if __name__ == "__main__":
    searcher = BaiduScholarSearcher()

    print("Testing Baidu Scholar search for 萜类合成酶...")
    articles = searcher.search("萜类合成酶", max_results=10)

    print(f"\nFound {len(articles)} articles")
    for a in articles[:3]:
        print(f"\nTitle: {a.title[:60]}...")
        print(f"Authors: {', '.join(a.authors[:3])}")
        print(f"Journal: {a.journal}, {a.year}")
        print(f"Abstract: {a.abstract[:100]}...")