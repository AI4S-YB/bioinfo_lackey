import os
import time
import json
import httpx
from typing import Dict, List, Any, Optional
from datetime import datetime
from dataclasses import dataclass
import xml.etree.ElementTree as ET


@dataclass
class PubMedArticle:
    pmid: str
    title: str
    abstract: str
    authors: List[str]
    journal: str
    pub_date: str
    year: int
    doi: Optional[str] = None

    def to_dict(self) -> Dict:
        return {
            "pmid": self.pmid,
            "title": self.title,
            "abstract": self.abstract,
            "authors": self.authors,
            "journal": self.journal,
            "pub_date": self.pub_date,
            "year": self.year,
            "doi": self.doi
        }

    def citation(self) -> str:
        authors_str = ", ".join(self.authors[:3]) if len(self.authors) > 3 else ", ".join(self.authors)
        if len(self.authors) > 3:
            authors_str += ", et al."
        return f"{authors_str}. {self.title}. {self.journal}. {self.year}."


class PubMedSearcher:
    BASE_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"

    def __init__(self, api_key: str = None):
        self.api_key = api_key
        self.email = "bioinfo_doctor@local"

    def _make_request(self, url: str, params: Dict = None, max_retries: int = 5) -> Optional[str]:
        import time as time_module

        for attempt in range(max_retries):
            try:
                default_params = {"api_key": self.api_key, "email": self.email} if self.api_key else {"email": self.email}
                if params:
                    default_params.update(params)

                with httpx.Client(timeout=60) as client:
                    response = client.get(url, params=default_params)
                    response.raise_for_status()
                    return response.text
            except Exception as e:
                print(f"Request attempt {attempt + 1}/{max_retries} failed: {e}")
                if attempt < max_retries - 1:
                    time_module.sleep(1.5)
                else:
                    return None
        return None

    def search(self, query: str, max_results: int = 50, date_range: str = None, sort_by: str = "relevance") -> List[str]:
        search_url = f"{self.BASE_URL}/esearch.fcgi"

        sort_mapping = {
            "relevance": "relevance",
            "cit": "cit",
            "pub_date": "pubdate"
        }
        sort_param = sort_mapping.get(sort_by, "relevance")

        params = {
            "db": "pubmed",
            "term": query,
            "retmax": max_results,
            "retmode": "json",
            "sort": sort_param
        }

        if date_range:
            params["datetype"] = "pdat"
            params["mindate"] = date_range.split("-")[0]
            params["maxdate"] = date_range.split("-")[1] if "-" in date_range else date_range

        result = self._make_request(search_url, params)
        if not result:
            return []

        try:
            data = json.loads(result)
            return data.get("esearchresult", {}).get("idlist", [])
        except:
            return []

    def fetch_articles(self, pmids: List[str]) -> List[PubMedArticle]:
        if not pmids:
            return []

        fetch_url = f"{self.BASE_URL}/efetch.fcgi"

        pmids_str = ",".join(pmids[:20])
        params = {
            "db": "pubmed",
            "id": pmids_str,
            "retmode": "xml",
            "rettype": "abstract"
        }

        xml_content = self._make_request(fetch_url, params)
        if not xml_content:
            return []

        return self._parse_xml(xml_content)

    def _parse_xml(self, xml_content: str) -> List[PubMedArticle]:
        articles = []

        try:
            root = ET.fromstring(xml_content)
            for article in root.findall(".//PubmedArticle"):
                try:
                    medline_citation = article.find(".//MedlineCitation")
                    if medline_citation is None:
                        continue

                    pmid_elem = medline_citation.find("PMID")
                    pmid = pmid_elem.text if pmid_elem is not None else ""

                    article_data = medline_citation.find("Article")
                    if article_data is None:
                        continue

                    title_elem = article_data.find("ArticleTitle")
                    title = title_elem.text if title_elem is not None else ""

                    abstract_elem = article_data.find("Abstract")
                    abstract = ""
                    if abstract_elem is not None:
                        abstract_parts = abstract_elem.findall("AbstractText")
                        abstract = " ".join([a.text for a in abstract_parts if a.text])

                    author_elems = article_data.findall("AuthorList/Author")
                    authors = []
                    for author in author_elems:
                        last_name = author.find("LastName")
                        fore_name = author.find("ForeName")
                        if last_name is not None and last_name.text:
                            name = last_name.text
                            if fore_name is not None and fore_name.text:
                                name = f"{fore_name.text} {name}"
                            authors.append(name)

                    journal_elem = article_data.find("Journal/Title")
                    journal = journal_elem.text if journal_elem is not None else ""

                    pub_date_elem = article_data.find("Journal/JournalIssue/PubDate")
                    pub_date = ""
                    year = 0
                    if pub_date_elem is not None:
                        year_elem = pub_date_elem.find("Year")
                        month_elem = pub_date_elem.find("Month")
                        day_elem = pub_date_elem.find("Day")

                        if year_elem is not None and year_elem.text:
                            year = int(year_elem.text)
                            pub_date = year_elem.text
                        if month_elem is not None and month_elem.text:
                            pub_date += f"-{month_elem.text}"
                        if day_elem is not None and day_elem.text:
                            pub_date += f"-{day_elem.text}"

                    if not year:
                        article_date = article.find(".//ArticleDate")
                        if article_date is not None:
                            year_elem = article_date.find("Year")
                            if year_elem is not None and year_elem.text:
                                year = int(year_elem.text)
                                pub_date = year_elem.text

                    article_ids = article.findall(".//PubmedData/ArticleIdList/ArticleId")
                    doi = None
                    for aid in article_ids:
                        if aid.get("DbName") == "doi":
                            doi = aid.text
                            break

                    if title and abstract:
                        articles.append(PubMedArticle(
                            pmid=pmid,
                            title=title,
                            abstract=abstract,
                            authors=authors,
                            journal=journal,
                            pub_date=pub_date,
                            year=year,
                            doi=doi
                        ))

                except Exception as e:
                    continue

        except Exception as e:
            print(f"XML parsing error: {e}")

        return articles

    def search_and_fetch(self, query: str, max_results: int = 30) -> List[PubMedArticle]:
        pmids = self.search(query, max_results=max_results)
        if not pmids:
            return []

        time.sleep(0.4)

        articles = self.fetch_articles(pmids)
        return articles


class LiteratureReviewGenerator:
    def __init__(self, llm_adapter=None):
        self.pubmed = PubMedSearcher()
        self.llm_adapter = llm_adapter

    def search_gene_literature(self, gene_name: str, time_period: str = None) -> List[PubMedArticle]:
        query = f'("{gene_name}"[Gene Name] OR "{gene_name}"[Title/Abstract]) AND English[Language]'
        if time_period:
            pmids = self.pubmed.search(query, max_results=50, date_range=time_period)
        else:
            pmids = self.pubmed.search(query, max_results=50)

        if not pmids:
            return []

        time.sleep(0.4)
        articles = self.pubmed.fetch_articles(pmids)
        return articles

    def search_pathway_literature(self, pathway_name: str, time_period: str = None) -> List[PubMedArticle]:
        query = f'("{pathway_name}"[Pathway Name] OR "{pathway_name}"[Title/Abstract]) AND English[Language]'
        if time_period:
            pmids = self.pubmed.search(query, max_results=50, date_range=time_period)
        else:
            pmids = self.pubmed.search(query, max_results=50)

        if not pmids:
            return []

        time.sleep(0.4)
        articles = self.pubmed.fetch_articles(pmids)
        return articles

    def generate_review_from_articles(
        self,
        articles: List[PubMedArticle],
        subject_name: str,
        is_gene: bool = True,
        species_data: dict = None
    ) -> str:
        if species_data is None:
            species_data = {"category": "all", "custom": None}

        if not articles:
            return "未找到相关文献"

        if not self.llm_adapter:
            citations = "\n".join([f"- {a.citation()} (PMID: {a.pmid})" for a in articles[:30]])
            return f"找到 {len(articles)} 篇相关文献:\n{citations}"

        articles_with_abstract = [a for a in articles if a.abstract and len(a.abstract) > 50]

        if len(articles_with_abstract) <= 20:
            literature_text = "\n\n".join([
                f"文献 {i+1} (PMID: {a.pmid}): {a.title}. {a.journal}. {a.year}. 摘要: {a.abstract[:300]}..."
                for i, a in enumerate(articles_with_abstract)
            ])
            references_text = "\n".join([
                f"{i+1}. {a.citation()} PMID: {a.pmid}" for i, a in enumerate(articles_with_abstract)
            ])
            return self._generate_final_review(literature_text, references_text, articles_with_abstract, subject_name, is_gene, species_data)

        batch_size = 30
        batches = [articles_with_abstract[i:i+batch_size] for i in range(0, len(articles_with_abstract), batch_size)]
        total_batches = len(batches)

        stage1_summaries = []
        for batch_idx, batch in enumerate(batches):
            print(f"[Literature Review] Processing batch {batch_idx+1}/{total_batches}...")
            batch_text = "\n\n".join([
                f"文献 {i+1} (PMID: {a.pmid}): {a.title}. {a.journal}. {a.year}. 摘要: {a.abstract[:250]}..."
                for i, a in enumerate(batch)
            ])

            summary_prompt = f"""请简要总结以下文献的主要内容，用50-100字概括这批文献的核心研究发现：

{batch_text}

只输出总结，不要其他内容。"""

            try:
                messages = [{"role": "user", "content": summary_prompt}]
                response = self.llm_adapter.chat(messages)
                if response and response.content:
                    stage1_summaries.append(f"【文献批次{batch_idx+1}】{response.content}")
            except Exception as e:
                print(f"Stage 1 batch {batch_idx} failed: {e}")
                continue

        references_text = "\n".join([
            f"{i+1}. {a.citation()} PMID: {a.pmid}" for i, a in enumerate(articles_with_abstract)
        ])

        category = species_data.get("category", "all") if species_data else "all"
        is_plant = category == "plant"
        is_animal = category == "animal"
        is_bacteria = category == "bacteria"
        is_fungi = category == "fungi"

        if is_gene:
            if is_plant:
                chapter4 = "应用价值与前景 (Application Value and Perspectives)\n阐述该基因在作物改良中的应用潜力、研究进展及药用植物价值"
            elif is_bacteria:
                chapter4 = "医学与工业应用 (Medical and Industrial Applications)\n阐述该基因与致病性的关联、抗菌靶点及工业应用潜力"
            elif is_fungi:
                chapter4 = "应用价值与前景 (Application Value and Perspectives)\n阐述该基因与真菌致病性的关联、工业酶生产及药用价值"
            elif is_animal or category == "all":
                chapter4 = "临床意义 (Clinical Significance)\n阐述该基因与疾病的关联、治疗靶点及临床应用潜力"
            else:
                chapter4 = "临床意义/相关性\n阐述与疾病的关联及临床应用潜力"
        else:
            if is_plant:
                chapter4 = "药用价值与应用前景 (Medicinal Value and Application Perspectives)\n阐述该通路与植物药用活性成分合成的关系及作物改良应用"
            elif is_bacteria:
                chapter4 = "医学与工业应用 (Medical and Industrial Applications)\n阐述该通路与细菌致病性的关联及工业生物技术应用"
            elif is_fungi:
                chapter4 = "应用价值与前景 (Application Value and Perspectives)\n阐述该通路与真菌致病性的关联及工业酶生产应用"
            elif is_animal or category == "all":
                chapter4 = "研究进展与临床相关性 (Research Progress and Clinical Relevance)\n阐述通路与疾病的关联及临床意义"
            else:
                chapter4 = "研究进展/相关性\n阐述与疾病的关联及研究进展"

        if not stage1_summaries:
            literature_text = "\n\n".join([
                f"文献 {i+1} (PMID: {a.pmid}): {a.title}. {a.journal}. {a.year}. 摘要: {a.abstract[:300]}..."
                for i, a in enumerate(articles_with_abstract[:20])
            ])
            return self._generate_final_review(literature_text, references_text, articles_with_abstract[:20], subject_name, is_gene, species_data)

        combined_summaries = "\n\n".join(stage1_summaries)
        final_prompt = f"""你是资深的生物信息学专家，请基于以下{len(articles_with_abstract)}篇PubMed英文文献的分批摘要，为{subject_name}撰写一篇正式的学术文献综述。

【写作原则 - 必须严格遵循】
1. 使用完整的段落撰写，全程使用流畅的正式学术 prose（切忌使用bullet points列表）
2. 时态规范：方法描述用过去时，已确立的科学事实用现在时
3. 用词精准：使用该领域标准术语，避免口语化表达
4. 引用规范：正文中的引用格式为[编号]，对应下方参考文献
5. 逻辑连贯：段落之间、句子之间需要有转折和过渡词（然而、此外、综上所述等）

【五个章节结构 - 必须包含】

## 1. 引言 (Introduction)
阐述研究背景与重要性，识别知识缺口

## 2. 结构/通路机制与功能
详述主要特征、分子机制、生物学功能

## 3. 研究进展
按时间线梳理重大发现，介绍前沿进展

## 4. {chapter4}

## 5. 总结与展望
概括研究共识，承认局限性，提出未来方向

【文献分批摘要】
{combined_summaries}

【参考文献 - 必须在正文中使用这些编号进行引用】
{references_text}

【输出要求】
- 全程使用中文撰写
- 必须使用完整的学术段落，禁止使用列表形式
- 每个章节不少于2-3个完整段落
- 文中必须准确使用[编号]引用文献
- 正文（不包括参考文献）字数控制在5000-10000字"""

        messages = [{"role": "user", "content": final_prompt}]
        try:
            response = self.llm_adapter.chat(messages)
            if response and response.content:
                return response.content
        except Exception as e:
            print(f"Final review generation failed: {e}")

        literature_text = "\n\n".join([
            f"文献 {i+1} (PMID: {a.pmid}): {a.title}. {a.journal}. {a.year}. 摘要: {a.abstract[:300]}..."
            for i, a in enumerate(articles_with_abstract[:20])
        ])
        return self._generate_final_review(literature_text, references_text, articles_with_abstract[:20], subject_name, is_gene, species_data)

    def _generate_final_review(self, literature_text: str, references_text: str, articles: List[PubMedArticle], subject_name: str, is_gene: bool, species_data: dict = None) -> str:
        if species_data is None:
            species_data = {"category": "all", "custom": None}

        category = species_data.get("category", "all")
        is_animal = category == "animal"
        is_plant = category == "plant"
        is_bacteria = category == "bacteria"
        is_fungi = category == "fungi"

        if is_gene:
            if is_animal or category == "all":
                prompt = f"""你是资深的生物信息学专家，请基于以下{len(articles)}篇PubMed英文文献，为基因{subject_name}撰写一篇正式的学术文献综述。

【写作原则 - 必须严格遵循】
1. 使用完整的段落撰写，全程使用流畅的正式学术 prose（切忌使用bullet points列表）
2. 时态规范：方法描述用过去时，已确立的科学事实用现在时
3. 用词精准：使用该领域标准术语，避免口语化表达
4. 引用规范：正文中的引用格式为[编号]，对应下方参考文献
5. 逻辑连贯：段落之间、句子之间需要有转折和过渡词（然而、此外、综上所述等）

【IMRAD结构要求 - 必须包含以下五个章节】

## 1. 引言 (Introduction)
- 阐述{subject_name}基因的研究背景与重要性
- 系统回顾相关研究的历史沿革
- 识别当前研究中的知识缺口（gap）
- 明确本研究综述的目的和范围

## 2. 基因结构与功能 (Gene Structure and Function)
- 描述该基因的染色体定位、基因结构（外显子数量等）
- 阐述编码蛋白的分子特征与结构域
- 详述该基因的主要生物学功能及其分子机制
- 讨论其在细胞过程或生理活动中的关键作用

## 3. 研究进展 (Research Progress)
- 按时间线或研究主题梳理主要研究发现
- 重点介绍近年来的突破性进展
- 分析不同研究方法得出的结论异同
- 讨论该领域目前存在的主要争议或未解问题

## 4. 临床意义 (Clinical Significance)
- 阐述该基因与人类疾病的关联
- 介绍作为治疗靶点或生物标志物的潜力
- 讨论临床应用前景与挑战

## 5. 总结与展望 (Conclusion and Perspectives)
- 概括当前研究的主要共识
- 客观承认本综述的局限性
- 提出未来研究的重点方向

【文献摘要】
{literature_text}

【参考文献 - 必须在正文中使用这些编号进行引用】
{references_text}

【输出要求】
- 全程使用中文撰写
- 必须使用完整的学术段落，禁止使用列表形式
- 每个章节不少于2-3个完整段落
- 文中必须准确使用[编号]引用文献
- 正文（不包括参考文献）字数控制在5000-10000字"""
            elif is_plant:
                prompt = f"""你是资深的植物生物信息学专家，请基于以下{len(articles)}篇PubMed英文文献，为植物基因{subject_name}撰写一篇正式的学术文献综述。

【写作原则 - 必须严格遵循】
1. 使用完整的段落撰写，全程使用流畅的正式学术 prose（切忌使用bullet points列表）
2. 时态规范：方法描述用过去时，已确立的科学事实用现在时
3. 用词精准：使用该领域标准术语，避免口语化表达
4. 引用规范：正文中的引用格式为[编号]，对应下方参考文献
5. 逻辑连贯：段落之间、句子之间需要有转折和过渡词（然而、此外、综上所述等）

【结构要求 - 必须包含以下五个章节】

## 1. 引言 (Introduction)
- 阐述{subject_name}基因在植物中的研究背景与重要性
- 系统回顾相关研究的历史沿革
- 识别当前研究中的知识缺口（gap）
- 明确本研究综述的目的和范围

## 2. 基因结构与功能 (Gene Structure and Function)
- 描述该基因的染色体定位、基因结构
- 阐述编码蛋白的分子特征与结构域
- 详述该基因在植物中的主要生物学功能（生长发育、抗逆等）
- 讨论其在植物细胞过程或生理活动中的关键作用

## 3. 研究进展 (Research Progress)
- 按时间线或研究主题梳理主要研究发现
- 重点介绍近年来的突破性进展
- 分析不同研究方法得出的结论异同
- 讨论该领域目前存在的主要争议或未解问题

## 4. 应用价值与前景 (Application Value and Perspectives)
- 阐述该基因在作物改良中的应用潜力
- 介绍作为抗逆/抗病靶点的研究进展
- 讨论药用植物活性成分合成中的价值
- 展望未来农业应用前景

## 5. 总结与展望 (Conclusion and Perspectives)
- 概括当前研究的主要共识
- 客观承认本综述的局限性
- 提出未来研究的重点方向

【文献摘要】
{literature_text}

【参考文献 - 必须在正文中使用这些编号进行引用】
{references_text}

【输出要求】
- 全程使用中文撰写
- 必须使用完整的学术段落，禁止使用列表形式
- 每个章节不少于2-3个完整段落
- 文中必须准确使用[编号]引用文献
- 正文（不包括参考文献）字数控制在5000-10000字"""
            elif is_bacteria:
                prompt = f"""你是资深的微生物学专家，请基于以下{len(articles)}篇PubMed英文文献，为细菌基因{subject_name}撰写一篇正式的学术文献综述。

【写作原则 - 必须严格遵循】
1. 使用完整的段落撰写，全程使用流畅的正式学术 prose（切忌使用bullet points列表）
2. 时态规范：方法描述用过去时，已确立的科学事实用现在时
3. 用词精准：使用该领域标准术语，避免口语化表达
4. 引用规范：正文中的引用格式为[编号]，对应下方参考文献
5. 逻辑连贯：段落之间、句子之间需要有转折和过渡词（然而、此外、综上所述等）

【结构要求 - 必须包含以下五个章节】

## 1. 引言 (Introduction)
- 阐述{subject_name}基因在细菌中的研究背景与重要性
- 系统回顾相关研究的历史沿革
- 识别当前研究中的知识缺口（gap）
- 明确本研究综述的目的和范围

## 2. 基因结构与功能 (Gene Structure and Function)
- 描述该基因的染色体定位、基因结构
- 阐述编码蛋白的分子特征与功能域
- 详述该基因在细菌中的主要生物学功能
- 讨论其在细菌生理代谢中的关键作用

## 3. 研究进展 (Research Progress)
- 按时间线或研究主题梳理主要研究发现
- 重点介绍近年来的突破性进展
- 分析不同研究方法得出的结论异同
- 讨论该领域目前存在的主要争议或未解问题

## 4. 医学与工业应用 (Medical and Industrial Applications)
- 阐述该基因与致病性的关联
- 介绍作为抗菌靶点的研究进展
- 讨论在工业生物技术中的应用潜力（酶工程、代谢工程等）
- 展望抗感染治疗和疫苗开发前景

## 5. 总结与展望 (Conclusion and Perspectives)
- 概括当前研究的主要共识
- 客观承认本综述的局限性
- 提出未来研究的重点方向

【文献摘要】
{literature_text}

【参考文献 - 必须在正文中使用这些编号进行引用】
{references_text}

【输出要求】
- 全程使用中文撰写
- 必须使用完整的学术段落，禁止使用列表形式
- 每个章节不少于2-3个完整段落
- 文中必须准确使用[编号]引用文献
- 正文（不包括参考文献）字数控制在5000-10000字"""
            elif is_fungi:
                prompt = f"""你是资深的真菌学专家，请基于以下{len(articles)}篇PubMed英文文献，为真菌基因{subject_name}撰写一篇正式的学术文献综述。

【写作原则 - 必须严格遵循】
1. 使用完整的段落撰写，全程使用流畅的正式学术 prose（切忌使用bullet points列表）
2. 时态规范：方法描述用过去时，已确立的科学事实用现在时
3. 用词精准：使用该领域标准术语，避免口语化表达
4. 引用规范：正文中的引用格式为[编号]，对应下方参考文献
5. 逻辑连贯：段落之间、句子之间需要有转折和过渡词（然而、此外、综上所述等）

【结构要求 - 必须包含以下五个章节】

## 1. 引言 (Introduction)
- 阐述{subject_name}基因在真菌中的研究背景与重要性
- 系统回顾相关研究的历史沿革
- 识别当前研究中的知识缺口（gap）
- 明确本研究综述的目的和范围

## 2. 基因结构与功能 (Gene Structure and Function)
- 描述该基因的染色体定位、基因结构
- 阐述编码蛋白的分子特征与功能域
- 详述该基因在真菌中的主要生物学功能
- 讨论其在真菌生长发育和代谢中的关键作用

## 3. 研究进展 (Research Progress)
- 按时间线或研究主题梳理主要研究发现
- 重点介绍近年来的突破性进展
- 分析不同研究方法得出的结论异同
- 讨论该领域目前存在的主要争议或未解问题

## 4. 应用价值与前景 (Application Value and Perspectives)
- 阐述该基因与真菌致病性的关联（如人类病原菌）
- 介绍在工业酶生产中的应用潜力
- 讨论药用真菌活性成分合成中的价值
- 展望生物技术和药物治疗应用前景

## 5. 总结与展望 (Conclusion and Perspectives)
- 概括当前研究的主要共识
- 客观承认本综述的局限性
- 提出未来研究的重点方向

【文献摘要】
{literature_text}

【参考文献 - 必须在正文中使用这些编号进行引用】
{references_text}

【输出要求】
- 全程使用中文撰写
- 必须使用完整的学术段落，禁止使用列表形式
- 每个章节不少于2-3个完整段落
- 文中必须准确使用[编号]引用文献
- 正文（不包括参考文献）字数控制在5000-10000字"""
            else:
                prompt = f"""你是资深的生物信息学专家，请基于以下{len(articles)}篇PubMed英文文献，为基因{subject_name}撰写一篇正式的学术文献综述。

【写作原则 - 必须严格遵循】
1. 使用完整的段落撰写，全程使用流畅的正式学术 prose（切忌使用bullet points列表）
2. 时态规范：方法描述用过去时，已确立的科学事实用现在时
3. 用词精准：使用该领域标准术语，避免口语化表达
4. 引用规范：正文中的引用格式为[编号]，对应下方参考文献
5. 逻辑连贯：段落之间、句子之间需要有转折和过渡词（然而、此外、综上所述等）

【IMRAD结构要求 - 必须包含以下五个章节】

## 1. 引言 (Introduction)
## 2. 基因结构与功能 (Gene Structure and Function)
## 3. 研究进展 (Research Progress)
## 4. 临床意义 (Clinical Significance)
## 5. 总结与展望 (Conclusion and Perspectives)

【文献摘要】
{literature_text}

【参考文献 - 必须在正文中使用这些编号进行引用】
{references_text}

【输出要求】
- 全程使用中文撰写
- 必须使用完整的学术段落，禁止使用列表形式
- 每个章节不少于2-3个完整段落
- 文中必须准确使用[编号]引用文献
- 正文（不包括参考文献）字数控制在5000-10000字"""
        else:
            if is_animal or category == "all":
                prompt = f"""你是资深的生物信息学专家，请基于以下{len(articles)}篇PubMed英文文献，为通路{subject_name}撰写一篇正式的学术文献综述。

【写作原则 - 必须严格遵循】
1. 使用完整的段落撰写，全程使用流畅的正式学术 prose（切忌使用bullet points列表）
2. 时态规范：方法描述用过去时，已确立的科学事实用现在时
3. 用词精准：使用该领域标准术语，避免口语化表达
4. 引用规范：正文中的引用格式为[编号]，对应下方参考文献
5. 逻辑连贯：段落之间、句子之间需要有转折和过渡词（然而、此外、综上所述等）

【IMRAD结构要求 - 必须包含以下五个章节】

## 1. 引言 (Introduction)
- 阐述{subject_name}通路的研究背景与重要性
- 系统回顾相关研究的历史沿革
- 识别当前研究中的知识缺口（gap）

## 2. 通路组分与分子机制 (Pathway Components and Molecular Mechanisms)
- 描述通路的主要组成元件及其相互作用网络
- 阐述信号转导机制与调控模式

## 3. 生物学功能 (Biological Functions)
- 归纳文献中报道的主要生物学功能
- 阐述通路在动物生理活动中的作用

## 4. 研究进展与临床相关性 (Research Progress and Clinical Relevance)
- 按时间线梳理通路研究的重大突破
- 重点介绍前沿发现
- 阐述通路与疾病的关联及临床意义
- 讨论作为治疗靶点的潜力

## 5. 总结与展望 (Conclusion and Perspectives)

【文献摘要】
{literature_text}

【参考文献 - 必须在正文中使用这些编号进行引用】
{references_text}

【输出要求】
- 全程使用中文撰写
- 必须使用完整的学术段落，禁止使用列表形式
- 每个章节不少于2-3个完整段落
- 文中必须准确使用[编号]引用文献
- 正文（不包括参考文献）字数控制在5000-10000字"""
            elif is_plant:
                prompt = f"""你是资深的植物生物信息学专家，请基于以下{len(articles)}篇PubMed英文文献，为植物通路{subject_name}撰写一篇正式的学术文献综述。

【写作原则 - 必须严格遵循】
1. 使用完整的段落撰写，全程使用流畅的正式学术 prose（切忌使用bullet points列表）
2. 时态规范：方法描述用过去时，已确立的科学事实用现在时
3. 用词精准：使用该领域标准术语，避免口语化表达
4. 引用规范：正文中的引用格式为[编号]，对应下方参考文献
5. 逻辑连贯：段落之间、句子之间需要有转折和过渡词（然而、此外、综上所述等）

【结构要求 - 必须包含以下五个章节】

## 1. 引言 (Introduction)
- 阐述{subject_name}通路在植物中的研究背景与重要性
- 系统回顾相关研究的历史沿革
- 识别当前研究中的知识缺口（gap）

## 2. 通路组分与分子机制 (Pathway Components and Molecular Mechanisms)
- 描述通路的主要组成元件及其相互作用网络
- 阐述信号转导机制与调控模式

## 3. 生物学功能 (Biological Functions)
- 归纳文献中报道的主要生物学功能
- 阐述通路在植物生长发育、抗逆响应中的作用

## 4. 药用价值与应用前景 (Medicinal Value and Application Perspectives)
- 阐述该通路与植物药用活性成分合成的关系
- 介绍在作物品质改良中的应用潜力
- 讨论抗逆育种中的应用前景

## 5. 总结与展望 (Conclusion and Perspectives)

【文献摘要】
{literature_text}

【参考文献 - 必须在正文中使用这些编号进行引用】
{references_text}

【输出要求】
- 全程使用中文撰写
- 必须使用完整的学术段落，禁止使用列表形式
- 每个章节不少于2-3个完整段落
- 文中必须准确使用[编号]引用文献
- 正文（不包括参考文献）字数控制在5000-10000字"""
            elif is_bacteria:
                prompt = f"""你是资深的微生物学专家，请基于以下{len(articles)}篇PubMed英文文献，为细菌通路{subject_name}撰写一篇正式的学术文献综述。

【写作原则 - 必须严格遵循】
1. 使用完整的段落撰写，全程使用流畅的正式学术 prose（切忌使用bullet points列表）
2. 时态规范：方法描述用过去时，已确立的科学事实用现在时
3. 用词精准：使用该领域标准术语，避免口语化表达
4. 引用规范：正文中的引用格式为[编号]，对应下方参考文献
5. 逻辑连贯：段落之间、句子之间需要有转折和过渡词（然而、此外、综上所述等）

【结构要求 - 必须包含以下五个章节】

## 1. 引言 (Introduction)
- 阐述{subject_name}通路在细菌中的研究背景与重要性
- 系统回顾相关研究的历史沿革

## 2. 通路组分与分子机制 (Pathway Components and Molecular Mechanisms)
- 描述通路的主要组成元件及其相互作用网络
- 阐述代谢通路与调控机制

## 3. 生物学功能 (Biological Functions)
- 归纳文献中报道的主要生物学功能
- 阐述通路在细菌代谢、致病性中的作用

## 4. 医学与工业应用 (Medical and Industrial Applications)
- 阐述该通路与细菌致病性的关联
- 介绍作为抗菌靶点的研究进展
- 讨论在工业生物技术中的应用潜力

## 5. 总结与展望 (Conclusion and Perspectives)

【文献摘要】
{literature_text}

【参考文献 - 必须在正文中使用这些编号进行引用】
{references_text}

【输出要求】
- 全程使用中文撰写
- 必须使用完整的学术段落，禁止使用列表形式
- 每个章节不少于2-3个完整段落
- 文中必须准确使用[编号]引用文献
- 正文（不包括参考文献）字数控制在5000-10000字"""
            elif is_fungi:
                prompt = f"""你是资深的真菌学专家，请基于以下{len(articles)}篇PubMed英文文献，为真菌通路{subject_name}撰写一篇正式的学术文献综述。

【写作原则 - 必须严格遵循】
1. 使用完整的段落撰写，全程使用流畅的正式学术 prose（切忌使用bullet points列表）
2. 时态规范：方法描述用过去时，已确立的科学事实用现在时
3. 用词精准：使用该领域标准术语，避免口语化表达
4. 引用规范：正文中的引用格式为[编号]，对应下方参考文献
5. 逻辑连贯：段落之间、句子之间需要有转折和过渡词（然而、此外、综上所述等）

【结构要求 - 必须包含以下五个章节】

## 1. 引言 (Introduction)
- 阐述{subject_name}通路在真菌中的研究背景与重要性
- 系统回顾相关研究的历史沿革

## 2. 通路组分与分子机制 (Pathway Components and Molecular Mechanisms)
- 描述通路的主要组成元件及其相互作用网络
- 阐述代谢通路与调控机制

## 3. 生物学功能 (Biological Functions)
- 归纳文献中报道的主要生物学功能
- 阐述通路在真菌生长发育、次级代谢中的作用

## 4. 应用价值与前景 (Application Value and Perspectives)
- 阐述该通路与真菌致病性的关联
- 介绍在工业酶生产中的应用潜力
- 讨论药用真菌活性成分合成中的价值

## 5. 总结与展望 (Conclusion and Perspectives)

【文献摘要】
{literature_text}

【参考文献 - 必须在正文中使用这些编号进行引用】
{references_text}

【输出要求】
- 全程使用中文撰写
- 必须使用完整的学术段落，禁止使用列表形式
- 每个章节不少于2-3个完整段落
- 文中必须准确使用[编号]引用文献
- 正文（不包括参考文献）字数控制在5000-10000字"""
            else:
                prompt = f"""你是资深的生物信息学专家，请基于以下{len(articles)}篇PubMed英文文献，为通路{subject_name}撰写一篇正式的学术文献综述。

【写作原则 - 必须严格遵循】
1. 使用完整的段落撰写，全程使用流畅的正式学术 prose
2. 引用规范：正文中的引用格式为[编号]

【五个章节】
## 1. 引言
## 2. 通路组分与分子机制
## 3. 生物学功能
## 4. 研究进展
## 5. 总结与展望

【文献摘要】
{literature_text}

【参考文献】
{references_text}

【输出要求】
- 全程使用中文撰写
- 必须使用完整的学术段落，禁止使用列表形式
- 正文（不包括参考文献）字数控制在5000-10000字"""

        messages = [{"role": "user", "content": prompt}]
        response = self.llm_adapter.chat(messages)
        return response.content if response else "综述生成失败"


def generate_literature_review(
    subject_name: str,
    search_type: str = "gene",
    llm_adapter=None
) -> Dict[str, Any]:
    generator = LiteratureReviewGenerator(llm_adapter)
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
        if is_gene:
            articles = generator.search_gene_literature(subject_name, period)
        else:
            articles = generator.search_pathway_literature(subject_name, period)

        all_articles.extend(articles)

        timeline_data.append({
            "period": label,
            "date_range": period,
            "article_count": len(articles),
            "pmids": [a.pmid for a in articles],
            "articles": [a.to_dict() for a in articles[:5]]
        })

        time.sleep(0.5)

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
    searcher = PubMedSearcher()

    print("Testing PubMed search for TP53...")
    articles = searcher.search_and_fetch("TP53", max_results=5)

    print(f"\nFound {len(articles)} articles")
    for a in articles:
        print(f"\nPMID: {a.pmid}")
        print(f"Title: {a.title}")
        print(f"Authors: {', '.join(a.authors[:3])}")
        print(f"Journal: {a.journal}, {a.year}")
        print(f"Abstract: {a.abstract[:200]}...")