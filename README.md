# Bioinfo Lackey (生信狗腿子)

**做最懂你的生信分析狗腿子**

一站式生物信息学分析平台，支持基因分析、通路富集分析、RNA-seq分析、文献综述生成等功能。

## 功能模块

### 1. 基因/通路分析
- 基因功能查询与分析
- 通路富集分析
- 疾病关联分析
- 可视化展示

### 2. RNA-seq 分析
- STAR 比对流程
- DESeq2 差异表达分析
- 支持批量样本处理

### 3. 文献综述生成
基于PubMed数据库，自动检索并生成学术文献综述。支持**物种**、**基因**和**通路**三种类型。

#### 物种文献综述
针对植物、动物、微生物等物种的整体研究现状进行综述：

**核心功能：**
- 物种分类学识别（科/属/种/目/纲/门）
- 中文物种名自动转换
- 融合4个文献数据库检索（PubMed、Semantic Scholar、Crossref、OpenAlex）
- 文献汇总去重，最多选择150篇高质量文献
- 防限流处理机制

**技术特点：**
- 两阶段生成策略：分批摘要 → 汇总综述
- 分批并行LLM调用（3批同时处理，每批50篇）
- 每批文献生成3000-5000字详细摘要
- 最终综述6000-8000字
- 文献数据持久化存储
- 超时重试机制（复用已有文献）
- 自动处理API限流（重试策略+延迟控制）

#### 基因/通路文献综述

**核心功能：**
- 多时间段文献检索（1900-1999, 2000-2009, 2010-2019, 2020-2026）
- 智能关键词转换（中文→英文）
- 分批摘要生成
- 学术格式参考文献引用

**生成格式：**
- 完整Markdown格式
- HTML网页预览
- 参考文献列表（编号对应正文引用）

**技术特点：**
- PubMed API 实时检索
- LLM 驱动的综述生成
- 自动DOI/PMID引用

### 4. LLM 集成
支持多种大语言模型 API：
- OpenAI GPT 系列
- Anthropic Claude 系列
- 本地模型兼容

## 项目结构

```
bioinfo_doctor/
├── src/
│   ├── interface/          # Web界面和API
│   │   ├── api.py         # FastAPI 后端服务
│   │   ├── web.py         # Streamlit Web界面
│   │   └── llm_adapter.py # LLM适配器
│   ├── services/          # 核心服务
│   │   ├── pubmed_searcher.py      # PubMed文献检索
│   │   ├── bing_academic_searcher.py  # Bing学术搜索
│   │   ├── baidu_scholar_searcher.py # 百度学术搜索
│   │   └── literature_review.py      # 文献综述生成
│   ├── bio_analyzer/      # 生物信息分析
│   ├── insight_engine/    # 洞察引擎
│   ├── report/            # 报告生成
│   ├── scheduler/        # 任务调度
│   ├── workflows/        # 分析流程
│   │   ├── rnaseq_pipeline.py   # RNA-seq流程
│   │   ├── star_pipeline.py    # STAR比对
│   │   └── deseq2_analyzer.py  # DESeq2分析
│   ├── config/            # 配置管理
│   └── utils/            # 工具函数
├── data/                 # 数据目录
│   └── literature_reviews/  # 文献综述存储
├── docs/                 # 文档
└── requirements.txt      # Python依赖
```

## 安装

```bash
# 克隆项目
git clone <repository_url>
cd bioinfo_doctor

# 安装依赖
pip install -r requirements.txt
```

## 使用方法

### 启动服务

```bash
# 启动 API 服务（端口8765）
uvicorn src.interface.api:app --port 8765 --host 0.0.0.0

# 启动 Web 界面（端口8501）
streamlit run src/interface/web.py --server.port 8501 --server.address 0.0.0.0
```

### Web 界面使用

1. 打开浏览器访问 http://localhost:8501
2. 选择功能模块：
   - **物种综述**：输入物种名（如菊属、水稻），自动生成物种研究文献综述
   - **基因/通路分析**：输入基因名或通路名进行生物信息分析
   - **文献综述**：输入基因或通路名称，自动生成文献综述
3. 查看历史记录，支持在线预览和下载

### 文献数据复用

物种综述支持文献数据复用：
- 首次检索文献后，数据会自动保存
- 如综述生成超时，可选择"复用已有文献"直接生成综述
- 无需重新检索，节省时间

### API 调用

```bash
# 健康检查
curl http://localhost:8765/api/health

# 文献综述生成
curl -X POST http://localhost:8765/api/literature/review \
  -H "Content-Type: application/json" \
  -d '{"gene_name": "TP53", "search_type": "gene"}'
```

## 文献综述功能

### 支持的搜索类型

| 类型 | 说明 | 示例 |
|------|------|------|
| 物种 (species) | 物种整体研究综述 | 水稻、拟南芥、菊属、桦木科 |
| 基因 (gene) | 基因相关文献 | TP53, BRCA1 |
| 通路 (pathway) | 通路相关文献 | MAPK, PI3K/AKT |

### 中文关键词支持

系统会自动将中文关键词转换为英文进行检索：

| 中文 | 英文 |
|------|------|
| 萜类 | terpenoid, terpene |
| 黄酮通路 | flavonoid pathway |
| 代谢通路 | metabolic pathway |

### 综述格式

生成的综述包含以下部分：
1. 摘要
2. 引言
3. 文献检索时间分布
4. 代表性文献（按年代）
5. 综述正文
6. 结论与展望
7. 参考文献

### 查看和下载

- **网页预览**：点击历史记录在新标签页打开
- **Markdown下载**：点击下载按钮获取.md文件
- **PDF转换**：可用Typora、VS Code插件等工具转换为PDF

## 依赖包

```
streamlit>=1.28.0       # Web界面
fastapi>=0.100.0        # API服务
uvicorn>=0.23.0         # ASGI服务器
httpx>=0.24.0           # HTTP客户端
biopython>=1.81         # 生物信息学
pydantic>=2.0.0         # 数据验证
python-multipart>=0.0.6 # 表单处理
jinja2>=3.1.0            # 模板引擎
markdown>=3.4.0         # Markdown渲染
beautifulsoup4>=4.12.0  # HTML解析
```

## 配置

首次使用需要配置 LLM API：

1. 访问 Web 界面的配置页面
2. 选择 API 提供商（OpenAI/Claude/本地模型）
3. 输入 API Key 和相关配置

## 注意事项

- PubMed API 可能有访问频率限制
- 文献综述生成需要配置有效的 LLM API
- 建议使用 VPN 以提高 PubMed 访问稳定性

## License

MIT License
