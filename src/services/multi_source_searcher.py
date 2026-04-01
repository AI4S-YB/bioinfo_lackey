import time
from typing import List, Optional
from dataclasses import dataclass
import requests
from urllib3.util.retry import Retry
from requests.adapters import HTTPAdapter

try:
    from paper_search_mcp.paper import Paper
    from paper_search_mcp.academic_platforms.pubmed import PubMedSearcher
    PAPER_SEARCH_AVAILABLE = True
except ImportError:
    PAPER_SEARCH_AVAILABLE = False
    Paper = None
    PubMedSearcher = None

from Bio import Medline
import io


@dataclass
class Article:
    pmid: str
    title: str
    authors: List[str]
    journal: str
    year: str
    abstract: str
    doi: str
    citation: str

    def to_dict(self):
        return {
            "pmid": self.pmid,
            "title": self.title,
            "authors": self.authors,
            "journal": self.journal,
            "year": self.year,
            "abstract": self.abstract,
            "doi": self.doi,
            "citation": self.citation
        }


class MultiSourceSearcher:
    def __init__(self):
        self.pubmed = PubMedSearcher() if PAPER_SEARCH_AVAILABLE else None
        self.session = self._create_session()

    def _create_session(self) -> requests.Session:
        session = requests.Session()
        retry_strategy = Retry(
            total=3,
            backoff_factor=1,
            status_forcelist=[429, 500, 502, 503, 504],
        )
        adapter = HTTPAdapter(max_retries=retry_strategy)
        session.mount("http://", adapter)
        session.mount("https://", adapter)
        session.headers.update({'Connection': 'close'})
        return session

    def search_pubmed(self, query: str, max_results: int = 50) -> List[Article]:
        articles = []
        try:
            if PAPER_SEARCH_AVAILABLE and self.pubmed:
                papers = self.pubmed.search(query, max_results=max_results)
                for p in papers:
                    authors_str = ", ".join(p.authors) if p.authors else "Unknown"
                    article = Article(
                        pmid=p.paper_id,
                        title=p.title,
                        authors=p.authors,
                        journal="",
                        year=p.published_date.year if p.published_date else "",
                        abstract=p.abstract or "",
                        doi=p.doi or "",
                        citation=f"{authors_str}. {p.title}. {p.published_date.year if p.published_date else ''}. doi: {p.doi}" if p.doi else f"{authors_str}. {p.title}."
                    )
                    articles.append(article)
        except Exception as e:
            print(f"PubMed search failed: {e}")

        if not articles:
            articles = self._search_pubmed_direct(query, max_results)

        return articles

    def _search_pubmed_direct(self, query: str, max_results: int = 50) -> List[Article]:
        articles = []
        search_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
        fetch_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"

        try:
            search_params = {
                'db': 'pubmed',
                'term': query,
                'retmax': max_results,
                'retmode': 'json',
                'sort': 'relevance'
            }
            resp = self.session.get(search_url, params=search_params, timeout=15)
            resp.raise_for_status()
            data = resp.json()
            ids = data.get('esearchresult', {}).get('idlist', [])

            if not ids:
                return articles

            time.sleep(0.5)

            fetch_params = {
                'db': 'pubmed',
                'id': ','.join(ids),
                'retmode': 'medline'
            }
            fetch_resp = self.session.get(fetch_url, params=fetch_params, timeout=30)
            fetch_resp.raise_for_status()

            records = Medline.parse(io.StringIO(fetch_resp.text))
            for record in records:
                try:
                    pmid = record.get('PMID', '')
                    title = record.get('TI', '')
                    authors = record.get('AU', [])
                    journal = record.get('JT', '') or record.get('TA', '')
                    year = record.get('DP', '')[:4] if record.get('DP') else ''
                    abstract = record.get('AB', '')
                    doi = record.get('AID', [])
                    if doi:
                        doi = [d.replace('[doi]', '').strip() for d in doi if 'doi' in d.lower()]
                        doi = doi[0] if doi else ''
                    else:
                        doi = ''

                    authors_str = ", ".join(authors) if authors else "Unknown"
                    citation = f"{authors_str}. {title}. {journal}. {year}."
                    if doi:
                        citation += f" doi: {doi}"

                    article = Article(
                        pmid=pmid,
                        title=title,
                        authors=authors,
                        journal=journal,
                        year=year,
                        abstract=abstract,
                        doi=doi,
                        citation=citation
                    )
                    articles.append(article)
                except Exception as e:
                    print(f"Error parsing record: {e}")
                    continue

        except Exception as e:
            print(f"Direct PubMed search failed: {e}")

        return articles

    def search_semantic_scholar(self, query: str, max_results: int = 30) -> List[Article]:
        articles = []
        url = "https://api.semanticscholar.org/graph/v1/paper/search"
        ss_session = None

        try:
            params = {
                'query': query,
                'limit': min(max_results, 100),
                'fields': 'paperId,title,authors,year,journal,abstract,externalIds,url'
            }
            headers = {'Accept': 'application/json', 'Connection': 'close'}

            ss_session = requests.Session()
            resp = ss_session.get(url, params=params, headers=headers, timeout=60)
            if resp.status_code == 200:
                data = resp.json()
                for item in data.get('data', []):
                    try:
                        pmid = item.get('externalIds', {}).get('PubMed', '')
                        title = item.get('title', '')
                        authors = [a.get('name', '') for a in item.get('authors', [])]
                        year = str(item.get('year', ''))
                        journal = item.get('journal', '')
                        abstract = item.get('abstract', '')
                        doi = item.get('externalIds', {}).get('DOI', '')
                        url_ss = item.get('url', '')

                        authors_str = ", ".join(authors) if authors else "Unknown"
                        citation = f"{authors_str}. {title}. {journal}. {year}." if journal else f"{authors_str}. {title}. {year}."
                        if doi:
                            citation += f" doi: {doi}"

                        article = Article(
                            pmid=pmid,
                            title=title,
                            authors=authors,
                            journal=journal,
                            year=year,
                            abstract=abstract,
                            doi=doi,
                            citation=citation
                        )
                        if pmid:
                            articles.append(article)
                    except Exception as e:
                        print(f"Error parsing Semantic Scholar record: {e}")
                        continue

        except Exception as e:
            print(f"Semantic Scholar search failed: {e}")
        finally:
            if ss_session:
                ss_session.close()

        return articles

    def search_crossref(self, query: str, max_results: int = 30) -> List[Article]:
        articles = []
        url = "https://api.crossref.org/works"

        try:
            params = {
                'query': query,
                'rows': min(max_results, 100)
            }
            headers = {'Accept': 'application/json'}

            resp = self.session.get(url, params=params, headers=headers, timeout=30)
            if resp.status_code == 200:
                data = resp.json()
                for item in data.get('message', {}).get('items', []):
                    try:
                        doi = item.get('DOI', '')
                        title = item.get('title', [''])[0] if item.get('title') else ''
                        authors = []
                        for author in item.get('author', []):
                            name = f"{author.get('given', '')} {author.get('family', '')}".strip()
                            if name:
                                authors.append(name)

                        date = item.get('published-print', {}) or item.get('published-online', {})
                        year = ''
                        if date and 'date-parts' in date:
                            date_parts = date['date-parts']
                            if date_parts and date_parts[0]:
                                year = str(date_parts[0][0])

                        journal = item.get('journal-title', '')
                        abstract = item.get('abstract', '')
                        if abstract:
                            import re
                            abstract = re.sub(r'<[^>]+>', '', abstract)

                        url_cr = item.get('URL', '')

                        authors_str = ", ".join(authors) if authors else "Unknown"
                        citation = f"{authors_str}. {title}. {journal}. {year}." if journal else f"{authors_str}. {title}. {year}."
                        if doi:
                            citation += f" doi: {doi}"

                        article = Article(
                            pmid='',
                            title=title,
                            authors=authors,
                            journal=journal,
                            year=year,
                            abstract=abstract,
                            doi=doi,
                            citation=citation
                        )
                        articles.append(article)

                    except Exception as e:
                        print(f"Error parsing Crossref record: {e}")
                        continue

        except Exception as e:
            print(f"Crossref search failed: {e}")

        return articles


    def search_openalex(self, query: str, max_results: int = 30) -> List[Article]:
        articles = []
        url = "https://api.openalex.org/works"

        try:
            params = {
                'search': query,
                'per_page': min(max_results, 100),
                'select': 'id,title,authorships,publication_year,primary_location,abstract_inverted_index,doi,concepts'
            }
            headers = {'Accept': 'application/json', 'Connection': 'close'}

            oa_session = requests.Session()
            resp = oa_session.get(url, params=params, headers=headers, timeout=60)
            oa_session.close()

            if resp.status_code == 200:
                data = resp.json()
                for item in data.get('results', []):
                    try:
                        title = item.get('title', '')
                        if not title:
                            continue

                        authors = []
                        for auth in item.get('authorships', [])[:10]:
                            author = auth.get('author', {})
                            name = author.get('display_name', '')
                            if name:
                                authors.append(name)

                        year = str(item.get('publication_year', ''))
                        doi = item.get('doi', '').replace('https://doi.org/', '') if item.get('doi') else ''

                        location = item.get('primary_location', {})
                        journal = ''
                        if location:
                            source = location.get('source', {})
                            journal = source.get('display_name', '') if source else ''

                        abstract = ''
                        if item.get('abstract_inverted_index'):
                            word_positions = item['abstract_inverted_index']
                            words = []
                            for word, positions in word_positions.items():
                                for pos in positions:
                                    words.append((pos, word))
                            words.sort(key=lambda x: x[0])
                            abstract = ' '.join([w[1] for w in words])

                        pmid = ''

                        authors_str = ", ".join(authors) if authors else "Unknown"
                        citation = f"{authors_str}. {title}. {journal}. {year}." if journal else f"{authors_str}. {title}. {year}."
                        if doi:
                            citation += f" doi: {doi}"

                        article = Article(
                            pmid=pmid,
                            title=title,
                            authors=authors,
                            journal=journal,
                            year=year,
                            abstract=abstract,
                            doi=doi,
                            citation=citation
                        )
                        articles.append(article)

                    except Exception as e:
                        print(f"Error parsing OpenAlex record: {e}")
                        continue

        except Exception as e:
            print(f"OpenAlex search failed: {e}")

        return articles

    def search_with_fallback(self, query: str, max_results: int = 50) -> List[Article]:
        articles = self.search_pubmed(query, max_results)

        if len(articles) < max_results // 2:
            print(f"PubMed returned only {len(articles)} results, trying Semantic Scholar...")
            ss_articles = self.search_semantic_scholar(query, max_results)
            existing_pmids = {a.pmid for a in articles}
            for a in ss_articles:
                if a.pmid and a.pmid not in existing_pmids:
                    articles.append(a)
                    existing_pmids.add(a.pmid)

        if len(articles) < max_results // 2:
            print(f"Still insufficient results, trying Crossref...")
            cr_articles = self.search_crossref(query, max_results)
            existing_dois = {a.doi for a in articles if a.doi}
            for a in cr_articles:
                if a.doi and a.doi not in existing_dois:
                    articles.append(a)
                    existing_dois.add(a.doi)

        return articles[:max_results]


def search_articles(query: str, max_results: int = 50) -> List[Article]:
    searcher = MultiSourceSearcher()
    return searcher.search_with_fallback(query, max_results)
