from typing import Dict, List, Any, Optional
from datetime import datetime
import json


class ReportGenerator:
    def __init__(self):
        self.template_dir = "templates"

    def generate(
        self,
        analysis_result: Dict[str, Any],
        interpretation: Dict[str, Any],
        format: str = "markdown"
    ) -> str:
        if format == "markdown":
            return self._generate_markdown(analysis_result, interpretation)
        elif format == "html":
            return self._generate_html(analysis_result, interpretation)
        elif format == "json":
            return self._generate_json(analysis_result, interpretation)
        else:
            return self._generate_markdown(analysis_result, interpretation)

    def _generate_markdown(
        self,
        analysis_result: Dict[str, Any],
        interpretation: Dict[str, Any]
    ) -> str:
        gene_name = interpretation.get("gene_name", analysis_result.get("gene_name", "Unknown"))
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        md_parts = []

        md_parts.append(f"# 🧬 {gene_name} 综合分析报告\n")
        md_parts.append(f"**生成时间**: {timestamp}\n")
        md_parts.append(f"**数据来源**: Bioinfo Doctor\n")
        md_parts.append("---\n")

        md_parts.append("## 📋 执行摘要\n")
        md_parts.append(f"""
本报告对基因 **{gene_name}** 进行了全面的生物信息学分析，包括序列分析、同源基因识别和文献调研。

**主要发现:**
- 序列类型: {analysis_result.get('sequence_type', '未知')}
- 序列长度: {analysis_result.get('length', 0)} bp
- 发现同源基因: {len(interpretation.get('orthologs', []))} 个
- 相关文献: {len(interpretation.get('papers', []))} 篇
""")

        md_parts.append("\n## 1. 序列分析结果\n")
        md_parts.append(f"""
| 属性 | 值 |
|------|-----|
| 基因ID | {analysis_result.get('gene_id', 'N/A')} |
| 基因名称 | {gene_name} |
| 序列类型 | {analysis_result.get('sequence_type', '未知')} |
| 序列长度 | {analysis_result.get('length', 0)} bp |
""")

        md_parts.append("\n## 2. 同源基因分析\n")
        orthologs = interpretation.get("orthologs", [])
        if orthologs:
            md_parts.append(f"共找到 **{len(orthologs)}** 个同源基因:\n\n")
            md_parts.append("| 基因名称 | 物种 | 相似度 | E-value | 功能描述 |\n")
            md_parts.append("|----------|------|--------|---------|----------|\n")
            for orth in orthologs[:10]:
                md_parts.append(
                    f"| {orth.get('gene_name', 'N/A')} | {orth.get('species_name', 'N/A')} | "
                    f"{orth.get('identity', 0):.1f}% | {orth.get('e_value', 0):.2e} | "
                    f"{orth.get('function', '未知')[:50]}... |\n"
                )
        else:
            md_parts.append("未找到同源基因信息。\n")

        md_parts.append("\n## 3. 相关文献\n")
        papers = interpretation.get("papers", [])
        if papers:
            md_parts.append(f"发现 **{len(papers)}** 篇相关文献:\n\n")
            for i, paper in enumerate(papers[:10], 1):
                md_parts.append(f"### {i}. {paper.get('title', 'Untitled')}\n")
                md_parts.append(f"- **作者**: {paper.get('authors', 'N/A')}\n")
                md_parts.append(f"- **期刊**: {paper.get('journal', 'N/A')}\n")
                md_parts.append(f"- **年份**: {paper.get('year', 'N/A')}\n")
                md_parts.append(f"- **PMID**: {paper.get('pmid', 'N/A')}\n")
                if paper.get('abstract'):
                    md_parts.append(f"- **摘要**: {paper.get('abstract', '')[:300]}...\n")
                md_parts.append("\n")
        else:
            md_parts.append("未找到相关文献。\n")

        md_parts.append("\n## 4. 通路信息\n")
        pathways = interpretation.get("pathways", [])
        if pathways:
            md_parts.append("参与的生物学通路:\n\n")
            for pathway in pathways:
                md_parts.append(f"- {pathway}\n")
        else:
            md_parts.append("暂无通路信息。\n")

        md_parts.append("\n## 5. AI 专家解读\n")
        summary = interpretation.get("summary", "")
        if summary:
            md_parts.append(f"{summary}\n")
        else:
            md_parts.append("AI解读生成失败，请查看原始分析结果。\n")

        md_parts.append("\n---\n")
        md_parts.append(f"*本报告由 Bioinfo Doctor 自动生成 | {timestamp}*\n")

        return "".join(md_parts)

    def _generate_html(
        self,
        analysis_result: Dict[str, Any],
        interpretation: Dict[str, Any]
    ) -> str:
        markdown_content = self._generate_markdown(analysis_result, interpretation)

        html_template = f"""
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{interpretation.get('gene_name', 'Gene')} Analysis Report</title>
    <style>
        body {{
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
            line-height: 1.6;
            max-width: 900px;
            margin: 0 auto;
            padding: 20px;
            color: #333;
        }}
        h1 {{ color: #2c3e50; border-bottom: 3px solid #3498db; padding-bottom: 10px; }}
        h2 {{ color: #34495e; border-bottom: 1px solid #bdc3c7; padding-bottom: 5px; }}
        table {{ border-collapse: collapse; width: 100%; margin: 20px 0; }}
        th, td {{ border: 1px solid #ddd; padding: 12px; text-align: left; }}
        th {{ background-color: #3498db; color: white; }}
        tr:nth-child(even) {{ background-color: #f9f9f9; }}
        .metadata {{ color: #7f8c8d; font-size: 0.9em; }}
        .paper {{ background-color: #ecf0f1; padding: 15px; margin: 10px 0; border-radius: 5px; }}
        .footer {{ text-align: center; color: #95a5a6; margin-top: 40px; padding-top: 20px; border-top: 1px solid #bdc3c7; }}
    </style>
</head>
<body>
    <pre>{markdown_content}</pre>
    <div class="footer">
        <p>Generated by Bioinfo Doctor | {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}</p>
    </div>
</body>
</html>
"""
        return html_template

    def _generate_json(
        self,
        analysis_result: Dict[str, Any],
        interpretation: Dict[str, Any]
    ) -> str:
        report_data = {
            "report_info": {
                "gene_name": interpretation.get("gene_name", analysis_result.get("gene_name")),
                "generated_at": datetime.now().isoformat(),
                "tool": "Bioinfo Doctor"
            },
            "sequence_analysis": analysis_result,
            "interpretation": interpretation
        }
        return json.dumps(report_data, indent=2, ensure_ascii=False)

    def save_report(
        self,
        content: str,
        filename: str,
        format: str = "markdown"
    ) -> str:
        import os
        from pathlib import Path

        output_dir = Path("data/reports")
        output_dir.mkdir(parents=True, exist_ok=True)

        if format == "markdown":
            filepath = output_dir / f"{filename}.md"
        elif format == "html":
            filepath = output_dir / f"{filename}.html"
        elif format == "json":
            filepath = output_dir / f"{filename}.json"
        else:
            filepath = output_dir / f"{filename}.txt"

        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(content)

        return str(filepath)