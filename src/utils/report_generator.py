import os
import json
from datetime import datetime
from typing import Dict, Any, Optional
from pathlib import Path


def generate_markdown_report(summary: Dict[str, Any], output_dir: str) -> str:
    md_file = os.path.join(output_dir, "analysis_report.md")

    project_stats = summary.get("project_stats", {})
    samples = summary.get("samples", {})
    config = summary.get("config", {})

    total_reads = project_stats.get('total_reads', 0)
    total_mapped = project_stats.get('total_mapped', 0)
    overall_rate = project_stats.get('overall_mapping_rate', 0)
    avg_rate = project_stats.get('avg_mapping_rate', 0)
    num_samples = project_stats.get('total_samples', 0)

    md_content = f"""# RNA-seq 分析报告

## 项目信息

- **项目名称**: {summary.get('project', 'N/A')}
- **生成时间**: {summary.get('created_at', datetime.now().isoformat())}
- **参考基因组**: {config.get('reference', 'N/A')}
- **注释文件**: {config.get('annotation', 'N/A')}
- **分析线程**: {config.get('threads', 'N/A')}

---

## 📊 项目概览

| 指标 | 数值 |
|------|------|
| 样本数 | {num_samples} |
| 总Reads数 | {total_reads:,} |
| 总比对Reads数 | {total_mapped:,} |
| 总体比对率 | {overall_rate:.2f}% |
| 平均比对率 | {avg_rate:.2f}% |

---

## 📋 样本详情

"""

    for sample_name, sample_data in samples.items():
        mapping_stats = sample_data.get("mapping_stats", {})

        md_content += f"""### {sample_name}

**状态**: {sample_data.get('qc_status', 'N/A')} → {sample_data.get('alignment_status', 'N/A')} → {sample_data.get('quantification_status', 'N/A')}

**输入文件**:
"""
        for f in sample_data.get("input_files", []):
            md_content += f"- `{os.path.basename(f)}`\n"

        if mapping_stats:
            ms_total = mapping_stats.get('total_reads', 0)
            ms_unique = mapping_stats.get('uniquely_mapped', 0)
            ms_multi = mapping_stats.get('multi_mapped', 0)
            ms_rate = mapping_stats.get('mapping_rate', 0)
            ms_unique_rate = mapping_stats.get('uniquely_mapped_rate', 0)

            md_content += f"""
**比对统计**:

| 指标 | 数值 |
|------|------|
| Total Reads | {ms_total:,} |
| Uniquely Mapped | {ms_unique:,} |
| Multi-mapped | {ms_multi:,} |
| Mapping Rate | {ms_rate:.2f}% |
| Uniquely Mapped Rate | {ms_unique_rate:.2f}% |

"""

        output_files = sample_data.get("output_files", {})
        if output_files:
            md_content += "**输出文件**:\n"
            for key, path in output_files.items():
                if path and os.path.exists(path):
                    md_content += f"- `{key}`: `{os.path.basename(path)}`\n"
            md_content += "\n"

        md_content += "---\n\n"

    md_content += """## 📁 输出文件结构

```
output_dir/
├── qc/                      # FastQC质量控制报告
├── fastp/                   # FastP过滤结果
├── alignment/               # 比对输出
├── quantification/          # featureCounts定量结果
├── multiqc/                # MultiQC汇总报告
├── samples/                 # 样本级结果
│   └── sample_name/
│       ├── aligned.sorted.bam
│       ├── aligned.sorted.bam.bai
│       └── alignment_stats.txt
├── analysis_report.md       # Markdown报告
├── analysis_report.html     # HTML报告
└── summary_report.json      # JSON数据
```

---

## 🔧 分析流程

1. **质量控制 (QC)**: FastQC + FastP
2. **序列比对 (Alignment)**: HISAT2/STAR
3. **定量分析 (Quantification)**: featureCounts
4. **报告生成 (Reporting)**: MultiQC

---

*此报告由 Bioinfo Doctor 自动生成*
"""

    with open(md_file, 'w', encoding='utf-8') as f:
        f.write(md_content)

    return md_file


def generate_html_report(summary: Dict[str, Any], output_dir: str) -> str:
    html_file = os.path.join(output_dir, "analysis_report.html")

    project_stats = summary.get("project_stats", {})
    samples = summary.get("samples", {})
    config = summary.get("config", {})

    total_reads = project_stats.get('total_reads', 0)
    overall_rate = project_stats.get('overall_mapping_rate', 0)
    avg_rate = project_stats.get('avg_mapping_rate', 0)
    num_samples = project_stats.get('total_samples', 0)

    samples_html = ""
    for sample_name, sample_data in samples.items():
        mapping_stats = sample_data.get("mapping_stats", {})

        files_html = ""
        output_files = sample_data.get("output_files", {})
        for key, path in output_files.items():
            if path and os.path.exists(path):
                files_html += f"<li><code>{key}</code>: {os.path.basename(path)}</li>"

        stats_html = ""
        if mapping_stats:
            ms_total = mapping_stats.get('total_reads', 0)
            ms_unique = mapping_stats.get('uniquely_mapped', 0)
            ms_multi = mapping_stats.get('multi_mapped', 0)
            ms_rate = mapping_stats.get('mapping_rate', 0)

            stats_html = f"""
            <div class="stats-grid">
                <div class="stat-card">
                    <div class="stat-value">{ms_total:,}</div>
                    <div class="stat-label">Total Reads</div>
                </div>
                <div class="stat-card">
                    <div class="stat-value">{ms_unique:,}</div>
                    <div class="stat-label">Uniquely Mapped</div>
                </div>
                <div class="stat-card">
                    <div class="stat-value">{ms_multi:,}</div>
                    <div class="stat-label">Multi-mapped</div>
                </div>
                <div class="stat-card">
                    <div class="stat-value">{ms_rate:.1f}%</div>
                    <div class="stat-label">Mapping Rate</div>
                </div>
            </div>
            """

        samples_html += f"""
        <div class="sample-card">
            <h3>📂 {sample_name}</h3>
            <p class="status">Status: {sample_data.get('qc_status', 'N/A')} → {sample_data.get('alignment_status', 'N/A')} → {sample_data.get('quantification_status', 'N/A')}</p>
            {stats_html}
            <details>
                <summary>Output Files</summary>
                <ul class="file-list">{files_html if files_html else '<li>No output files</li>'}</ul>
            </details>
        </div>
        """

    created_at = summary.get('created_at', '')[:19] if summary.get('created_at') else datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    html_content = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>RNA-seq Analysis Report - {summary.get('project', 'Bioinfo Doctor')}</title>
    <style>
        * {{ margin: 0; padding: 0; box-sizing: border-box; }}
        body {{
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif;
            background: linear-gradient(135deg, #1a1a2e 0%, #16213e 100%);
            color: #e0e0e0;
            min-height: 100vh;
            padding: 20px;
        }}
        .container {{
            max-width: 1200px;
            margin: 0 auto;
        }}
        .header {{
            text-align: center;
            padding: 40px 20px;
            background: rgba(255,255,255,0.05);
            border-radius: 16px;
            margin-bottom: 30px;
            backdrop-filter: blur(10px);
        }}
        .header h1 {{
            font-size: 2.5em;
            margin-bottom: 10px;
            background: linear-gradient(90deg, #00d4ff, #7c3aed);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
        }}
        .header .meta {{
            color: #888;
            font-size: 0.9em;
        }}
        .overview {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 20px;
            margin-bottom: 30px;
        }}
        .overview-card {{
            background: rgba(255,255,255,0.05);
            border-radius: 12px;
            padding: 20px;
            text-align: center;
            border: 1px solid rgba(255,255,255,0.1);
        }}
        .overview-card .value {{
            font-size: 2em;
            font-weight: bold;
            color: #00d4ff;
        }}
        .overview-card .label {{
            color: #888;
            margin-top: 5px;
        }}
        .section {{
            background: rgba(255,255,255,0.05);
            border-radius: 12px;
            padding: 25px;
            margin-bottom: 20px;
            border: 1px solid rgba(255,255,255,0.1);
        }}
        .section h2 {{
            color: #7c3aed;
            margin-bottom: 20px;
            padding-bottom: 10px;
            border-bottom: 2px solid rgba(124,58,237,0.3);
        }}
        .stats-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
            gap: 15px;
            margin: 15px 0;
        }}
        .stat-card {{
            background: rgba(0,0,0,0.3);
            border-radius: 8px;
            padding: 15px;
            text-align: center;
        }}
        .stat-card .stat-value {{
            font-size: 1.5em;
            font-weight: bold;
            color: #10b981;
        }}
        .stat-card .stat-label {{
            font-size: 0.85em;
            color: #888;
            margin-top: 5px;
        }}
        .sample-card {{
            background: rgba(0,0,0,0.2);
            border-radius: 10px;
            padding: 20px;
            margin-bottom: 15px;
            border-left: 4px solid #7c3aed;
        }}
        .sample-card h3 {{
            color: #00d4ff;
            margin-bottom: 10px;
        }}
        .sample-card .status {{
            color: #888;
            font-size: 0.9em;
            margin-bottom: 15px;
        }}
        .file-list {{
            list-style: none;
            padding-left: 0;
        }}
        .file-list li {{
            padding: 5px 0;
            border-bottom: 1px solid rgba(255,255,255,0.05);
        }}
        details {{ margin-top: 10px; }}
        summary {{
            cursor: pointer;
            color: #888;
            padding: 5px 0;
        }}
        summary:hover {{ color: #fff; }}
        .footer {{
            text-align: center;
            padding: 30px;
            color: #666;
            font-size: 0.9em;
        }}
        .config-info {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(250px, 1fr));
            gap: 10px;
            margin-top: 15px;
        }}
        .config-item {{
            background: rgba(0,0,0,0.2);
            padding: 10px 15px;
            border-radius: 6px;
        }}
        .config-item strong {{
            color: #00d4ff;
        }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>🧬 RNA-seq 分析报告</h1>
            <p class="meta">项目: {summary.get('project', 'N/A')} | 生成时间: {created_at}</p>
        </div>

        <div class="overview">
            <div class="overview-card">
                <div class="value">{num_samples}</div>
                <div class="label">样本数</div>
            </div>
            <div class="overview-card">
                <div class="value">{total_reads:,}</div>
                <div class="label">总Reads</div>
            </div>
            <div class="overview-card">
                <div class="value">{overall_rate:.1f}%</div>
                <div class="label">总比对率</div>
            </div>
            <div class="overview-card">
                <div class="value">{avg_rate:.1f}%</div>
                <div class="label">平均比对率</div>
            </div>
        </div>

        <div class="section">
            <h2>⚙️ 项目配置</h2>
            <div class="config-info">
                <div class="config-item"><strong>参考基因组:</strong> {config.get('reference', 'N/A')}</div>
                <div class="config-item"><strong>注释文件:</strong> {os.path.basename(config.get('annotation', 'N/A'))}</div>
                <div class="config-item"><strong>分析线程:</strong> {config.get('threads', 'N/A')}</div>
                <div class="config-item"><strong>输入目录:</strong> {config.get('input_dir', 'N/A')}</div>
            </div>
        </div>

        <div class="section">
            <h2>📋 样本详情</h2>
            {samples_html if samples_html else '<p>No samples found</p>'}
        </div>

        <div class="section">
            <h2>📁 输出文件结构</h2>
            <pre style="background: rgba(0,0,0,0.3); padding: 15px; border-radius: 8px; overflow-x: auto;">
output_dir/
├── qc/                      # FastQC质量控制报告
├── fastp/                   # FastP过滤结果
├── alignment/               # 比对输出
├── quantification/          # featureCounts定量结果
├── multiqc/                # MultiQC汇总报告
├── samples/                 # 样本级结果
│   └── sample_name/
│       ├── aligned.sorted.bam
│       ├── aligned.sorted.bam.bai
│       └── alignment_stats.txt
├── analysis_report.md       # Markdown报告
├── analysis_report.html     # HTML报告
└── summary_report.json      # JSON数据
            </pre>
        </div>

        <div class="footer">
            <p>🤖 此报告由 <strong>Bioinfo Doctor</strong> 自动生成</p>
            <p>基于大模型的智能生信分析平台</p>
        </div>
    </div>
</body>
</html>
"""

    with open(html_file, 'w', encoding='utf-8') as f:
        f.write(html_content)

    return html_file


def generate_full_report(summary: Dict[str, Any], output_dir: str) -> Dict[str, str]:
    md_file = generate_markdown_report(summary, output_dir)
    html_file = generate_html_report(summary, output_dir)

    return {
        "markdown": md_file,
        "html": html_file
    }


if __name__ == "__main__":
    import json
    with open("demo/output/ecoli_test/summary_report.json") as f:
        summary = json.load(f)

    output_dir = "demo/output/ecoli_test"
    result = generate_full_report(summary, output_dir)
    print(f"Markdown: {result['markdown']}")
    print(f"HTML: {result['html']}")