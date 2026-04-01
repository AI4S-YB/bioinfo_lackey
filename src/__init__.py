"""
Bioinfo Lackey (生信狗腿子) - 做最懂你的生信分析狗腿子
"""

__version__ = "0.1.0"
__author__ = "Bioinfo Lackey Team"


def main():
    print("""
    🐕 Bioinfo Lackey 🐕 (生信狗腿子)

    做最懂你的生信分析狗腿子

    使用方法:

    1. 启动 Web 界面:
       streamlit run src/interface/web.py

    2. 启动 API 服务:
       uvicorn src.interface.api:app --reload

    3. 导入使用:
       from src.bio_analyzer import BioAnalyzer
       from src.insight_engine import InsightEngine
    """)


if __name__ == "__main__":
    main()
