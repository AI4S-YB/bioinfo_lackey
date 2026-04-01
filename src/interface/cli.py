import click
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from src.bio_analyzer import BioAnalyzer
from src.insight_engine import InsightEngine
from src.report import ReportGenerator
from src.interface.llm_adapter import LLMFactory
from src.config import ConfigManager


@click.group()
def cli():
    """Bioinfo Doctor - 基于大模型的智能生信分析平台"""
    pass


@cli.command()
@click.option('--data-type', '-t', default='nucleotide', help='数据类型: nucleotide, protein, fasta')
@click.option('--input', '-i', required=True, help='输入序列或文件路径')
@click.option('--objective', '-o', required=True, help='分析目标')
@click.option('--output', '-w', default='report.md', help='输出报告文件')
@click.option('--format', '-f', default='markdown', type=click.Choice(['markdown', 'html', 'json']), help='报告格式')
def analyze(data_type, input, objective, output, format):
    """执行生信分析"""
    click.echo(f"🔬 开始分析...")
    click.echo(f"数据类型: {data_type}")
    click.echo(f"分析目标: {objective}")

    sequence = input
    if Path(input).exists():
        with open(input, 'r') as f:
            sequence = f.read()
        click.echo(f"已读取文件: {input}")

    config = ConfigManager()
    active_provider = config.get_active_provider()

    if not active_provider:
        click.echo("⚠️  未配置API服务商，请先运行 'bioinfo-doctor config'")
        analyzer = BioAnalyzer()
    else:
        click.echo(f"✅ 使用服务商: {active_provider.name} ({active_provider.default_model})")
        llm_adapter = LLMFactory.create_adapter(
            provider_type=active_provider.id,
            api_key=active_provider.api_key,
            base_url=active_provider.base_url,
            model=active_provider.default_model
        )
        analyzer = BioAnalyzer()
        analyzer.set_llm_adapter(llm_adapter)

    insight = InsightEngine()
    if active_provider:
        insight.set_llm_adapter(llm_adapter)

    click.echo("⏳ 执行序列分析...")
    analysis_result = analyzer.analyze(data_type, sequence, objective)

    click.echo("⏳ 执行智能解读...")
    interpretation = insight.interpret(analysis_result)

    click.echo("⏳ 生成报告...")
    report_gen = ReportGenerator()
    report_content = report_gen.generate(analysis_result, interpretation, format=format)

    with open(output, 'w', encoding='utf-8') as f:
        f.write(report_content)

    click.echo(f"✅ 报告已保存到: {output}")


@cli.group()
def config():
    """API配置管理"""
    pass


@config.command('list')
def list_providers():
    """列出所有已配置的服务商"""
    cfg = ConfigManager()
    providers = cfg.get_all_providers()
    templates = cfg.get_provider_templates()

    if not providers:
        click.echo("暂无已配置的服务商。")
        click.echo("\n支持的模板:")
        for pid, template in templates.items():
            click.echo(f"  - {template['name']} ({pid})")
        return

    click.echo("已配置的服务商:")
    for p in providers:
        status = "🟢 使用中" if p.is_active else "⚪ 未激活"
        click.echo(f"  {p.name} [{p.id}] - {status}")


@config.command('add')
@click.option('--type', '-t', required=True, help='服务商类型')
@click.option('--name', '-n', required=True, help='服务商名称')
@click.option('--url', '-u', required=True, help='API地址')
@click.option('--key', '-k', default='', help='API Key')
@click.option('--model', '-m', required=True, help='模型名称')
def add_provider(type, name, url, key, model):
    """添加新的服务商"""
    from src.config import APIProvider
    import time

    provider = APIProvider(
        id=f"{type}_{int(time.time())}",
        name=name,
        base_url=url,
        api_key=key,
        models=[model],
        default_model=model
    )

    cfg = ConfigManager()
    valid, msg = cfg.validate_provider(provider)

    if not valid:
        click.echo(f"❌ 配置无效: {msg}")
        return

    cfg.add_provider(provider)
    click.echo(f"✅ 已添加服务商: {name}")


@config.command('activate')
@click.option('--id', '-i', required=True, help='服务商ID')
def activate(id):
    """激活指定的服务商"""
    cfg = ConfigManager()
    if cfg.set_active_provider(id):
        click.echo(f"✅ 已激活服务商")
    else:
        click.echo(f"❌ 激活失败，服务商不存在")


if __name__ == '__main__':
    cli()