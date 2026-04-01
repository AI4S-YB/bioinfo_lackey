import os
import json
import httpx
from typing import Dict, Any, Optional, List
from datetime import datetime
from pathlib import Path


class LiteratureReviewGenerator:
    def __init__(self, api_base: str = "http://localhost:8765/api"):
        self.api_base = api_base

    def get_llm_response(self, prompt: str, system_prompt: str = None) -> str:
        try:
            response = httpx.get(
                f"{self.api_base}/llm/chat",
                params={
                    "message": prompt,
                    "provider": "default"
                },
                timeout=120
            )

            if response.status_code == 200:
                data = response.json()
                return data.get("response", "")
            else:
                return f"API请求失败: {response.status_code}"
        except Exception as e:
            return f"请求错误: {str(e)}"

    def search_literature(self, gene_name: str) -> Dict[str, Any]:
        prompt = f"""请搜索关于基因 {gene_name} 的相关文献信息，包括：
1. 该基因的基本功能和作用
2. 主要的研究发现
3. 相关的疾病或生物学过程
4. 重要的参考文献（如果有）

请用中文回答，结构清晰。"""

        system_prompt = """你是一个专业的生物医学文献助手。请根据用户提供的基因名，搜索相关的科学文献信息，并提供一个简洁的综述。"""

        response = self.get_llm_response(prompt, system_prompt)

        return {
            "gene_name": gene_name,
            "search_time": datetime.now().isoformat(),
            "literature_review": response,
            "status": "success" if not response.startswith("请求") else "error"
        }

    def generate_markdown_review(self, gene_name: str, review_content: str) -> str:
        md_content = f"""# {gene_name} 基因文献综述

## 基本信息

- **基因名**: {gene_name}
- **生成时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
- **数据来源**: Bioinfo Doctor LLM

---

## 文献综述

{review_content}

---

## 使用说明

本综述由大语言模型基于公开的科学文献信息生成，仅供参考。如需进行深入研究，请查阅原始文献。

---

*由 Bioinfo Doctor 自动生成 | {datetime.now().strftime('%Y-%m-%d')}`
        return md_content

    def save_review(self, gene_name: str, review_content: str, output_dir: str = "data/literature_reviews") -> Dict[str, str]:
        os.makedirs(output_dir, exist_ok=True)

        safe_gene_name = gene_name.replace("/", "_").replace("\\", "_")
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        md_content = self.generate_markdown_review(gene_name, review_content)

        md_file = os.path.join(output_dir, f"{safe_gene_name}_{timestamp}.md")
        with open(md_file, 'w', encoding='utf-8') as f:
            f.write(md_content)

        json_file = os.path.join(output_dir, f"{safe_gene_name}_{timestamp}.json")
        with open(json_file, 'w', encoding='utf-8') as f:
            json.dump({
                "gene_name": gene_name,
                "review_content": review_content,
                "generated_at": datetime.now().isoformat(),
                "markdown_file": md_file
            }, f, ensure_ascii=False, indent=2)

        return {
            "markdown": md_file,
            "json": json_file,
            "gene_name": gene_name,
            "timestamp": timestamp
        }


def generate_gene_review(gene_name: str, api_base: str = "http://localhost:8765/api") -> Dict[str, Any]:
    generator = LiteratureReviewGenerator(api_base)

    result = generator.search_literature(gene_name)

    if result["status"] == "success":
        saved_files = generator.save_review(gene_name, result["literature_review"])
        result["files"] = saved_files
        result["markdown_content"] = generator.generate_markdown_review(gene_name, result["literature_review"])

    return result


if __name__ == "__main__":
    result = generate_gene_review("TP53")
    print(f"Status: {result['status']}")
    print(f"Files: {result.get('files', {})}")
    print(f"Review (first 500 chars): {result['literature_review'][:500]}...")