import streamlit as st
import httpx
import os
import glob
from datetime import datetime
import time


def get_api_base():
    return st.session_state.get('api_base', "http://localhost:8765/api")


def init_session_state():
    if 'api_base' not in st.session_state:
        st.session_state.api_base = "http://localhost:8765/api"
    if 'providers' not in st.session_state:
        st.session_state.providers = []
    if 'active_provider' not in st.session_state:
        st.session_state.active_provider = None
    if 'analysis_history' not in st.session_state:
        st.session_state.analysis_history = []
    if 'current_tab' not in st.session_state:
        st.session_state.current_tab = "analysis"
    if 'health_error' not in st.session_state:
        st.session_state.health_error = None


def check_server_health():
    try:
        url = f"{get_api_base()}/health"
        response = httpx.get(url, timeout=5)
        return response.status_code == 200
    except Exception as e:
        st.session_state.health_error = str(e)
        return False


def get_providers():
    try:
        url = f"{get_api_base()}/config/providers"
        response = httpx.get(url, timeout=10)
        if response.status_code == 200:
            return response.json()
        else:
            st.warning(f"API返回错误: {response.status_code}")
    except Exception as e:
        st.warning(f"连接API失败: {str(e)}")
    return None


def add_provider(provider_data):
    try:
        response = httpx.post(f"{get_api_base()}/config/providers", json=provider_data, timeout=10)
        return response.status_code in [200, 201]
    except Exception as e:
        st.error(f"添加失败: {str(e)}")
        return False


def delete_provider(provider_id):
    try:
        response = httpx.delete(f"{get_api_base()}/config/providers/{provider_id}", timeout=10)
        return response.status_code == 200
    except:
        return False


def set_active_provider(provider_id):
    try:
        response = httpx.post(f"{get_api_base()}/config/providers/{provider_id}/activate", timeout=10)
        return response.status_code == 200
    except:
        return False


def submit_analysis(data_type, sequence_or_file, objective):
    try:
        response = httpx.post(
            f"{get_api_base()}/analyze",
            json={
                "data_type": data_type,
                "sequence": sequence_or_file,
                "objective": objective
            },
            timeout=300
        )
        if response.status_code == 200:
            return response.json()
        else:
            return {"error": f"分析失败: {response.status_code}"}
    except Exception as e:
        return {"error": f"请求失败: {str(e)}"}


def get_analysis_result(task_id):
    try:
        response = httpx.get(f"{get_api_base()}/analyze/{task_id}", timeout=30)
        if response.status_code == 200:
            return response.json()
    except:
        pass
    return None


def render_settings_page():
    st.header("⚙️ API配置")

    with st.expander("🔍 调试信息", expanded=True):
        st.write(f"**API地址**: {get_api_base()}")
        if check_server_health():
            st.success("✅ API服务正常")
        else:
            st.error(f"❌ API服务异常")
            if hasattr(st.session_state, 'health_error'):
                st.caption(f"错误: {st.session_state.health_error}")
            st.caption("请检查后端服务是否在8765端口运行")

    data = get_providers()
    if data is None:
        st.error("无法获取服务商配置")
        return

    templates = data.get("templates", {})
    user_providers = data.get("user_providers", [])

    st.subheader("服务商模板")
    cols = st.columns(3)
    for i, (pid, template) in enumerate(templates.items()):
        with cols[i % 3]:
            with st.expander(f"{template.get('name', pid)}", expanded=False):
                st.write(f"**API地址**: {template.get('base_url', 'N/A')}")
                st.write(f"**支持模型**: {', '.join(template.get('models', [])[:3])}...")
                st.write(f"**支持函数调用**: {'✅' if template.get('supports_function_calling') else '❌'}")
                st.write(f"**需要API Key**: {'✅' if template.get('requires_key') else '❌'}")

    st.divider()

    col1, col2 = st.columns([1, 1])

    with col1:
        st.subheader("➕ 添加自定义API服务商")

        provider_type = st.selectbox(
            "服务商类型",
            options=list(templates.keys()),
            format_func=lambda x: templates[x].get('name', x),
            key="provider_type_select"
        )

        template = templates[provider_type]

        provider_name = st.text_input("服务商名称", value=template.get('name', ''), key="provider_name_input")

        if provider_type == 'custom':
            base_url = st.text_input(
                "API地址",
                placeholder="https://api.example.com/v1",
                help="支持OpenAI兼容格式的API地址"
            )
        else:
            base_url = template.get('base_url', '')
            st.text_input("API地址", value=base_url, disabled=True)

        api_key = ""
        if template.get('requires_key'):
            api_key = st.text_input(
                "API Key",
                type="password",
                placeholder="sk-...",
                help="请输入您的API密钥"
            )

        model_options = template.get('models', []) if template.get('models') else ["默认"]
        default_model = st.selectbox(
            "选择模型",
            options=model_options if model_options else ["gpt-4o"],
            index=0
        )

        custom_model = st.text_input(
            "或输入自定义模型名",
            placeholder="如: gpt-4o",
            help="如果上面的模型列表没有您需要的模型，可以直接输入"
        )

        selected_model = custom_model if custom_model else default_model

        if st.button("添加", type="primary", use_container_width=True):
            if not api_key and template.get('requires_key'):
                st.error("API Key不能为空")
            elif not selected_model:
                st.error("请选择或输入模型")
            else:
                provider_data = {
                    "id": f"{provider_type}_{int(time.time())}",
                    "name": provider_name,
                    "base_url": base_url,
                    "api_key": api_key,
                    "default_model": selected_model,
                    "is_active": False
                }
                if add_provider(provider_data):
                    st.success("添加成功!")
                    time.sleep(1)
                    st.rerun()
                else:
                    st.error("添加失败")

    with col2:
        st.subheader("📋 已配置的服务商")

        providers_data = get_providers()
        if providers_data and 'user_providers' in providers_data:
            for p in providers_data['user_providers']:
                is_active = p.get('is_active', False)
                active_label = " 🟢 使用中" if is_active else ""

                with st.container(border=True):
                    col_a, col_b = st.columns([3, 1])
                    with col_a:
                        st.write(f"**{p.get('name', 'Unknown')}**{active_label}")
                        st.caption(f"模型: {p.get('default_model', 'N/A')}")
                        base_url = p.get('base_url', '')
                        st.caption(f"地址: {base_url[:50]}..." if base_url else "地址: N/A")
                    with col_b:
                        if not is_active:
                            if st.button("激活", key=f"activate_{p.get('id')}", use_container_width=True):
                                if set_active_provider(p.get('id')):
                                    st.rerun()
                        if st.button("删除", key=f"delete_{p.get('id')}", use_container_width=True, type="secondary"):
                            if delete_provider(p.get('id')):
                                st.rerun()
        else:
            st.info("暂无已配置的服务商，请添加")


def render_rnaseq_page():
    st.subheader("📊 RNA-seq 完整分析流程")

    col_aligner, col_env = st.columns([1, 1])

    with col_aligner:
        aligner = st.selectbox(
            "🔧 选择比对工具",
            options=["hisat2", "star"],
            format_func=lambda x: "🧬 HISAT2" if x == "hisat2" else "⭐ STAR",
            help="HISAT2: 快速高效，适合常规分析\nSTAR: 敏感度高，适合新物种或复杂转录本"
        )

    conda_env_name = "rna-seq" if aligner == "hisat2" else "star-rnaseq"
    conda_env_path = os.path.expanduser(f"~/miniconda3/envs/{conda_env_name}")

    with col_env:
        with st.expander("🔍 环境状态检查", expanded=True):
            if os.path.exists(conda_env_path):
                st.success(f"✅ {aligner} 环境已配置: {conda_env_path}")
            else:
                st.error(f"❌ {aligner} 环境未找到")
                st.warning("需要安装RNA-Seq分析环境才能继续")

                env_file = "environment_rnaseq.yaml" if aligner == "hisat2" else "environment_star.yaml"
                st.caption(f"配置文件: {env_file}")

                if st.button("🔧 安装环境", key="install_rnaseq_env", type="primary"):
                    with st.status("正在安装环境...", expanded=True) as status:
                        status.update(label="正在安装RNA-Seq分析环境...", state="running")
                        st.info("这可能需要几分钟时间，请耐心等待...")

                        try:
                            import subprocess
                            result = subprocess.run(
                                ["mamba", "env", "create", "-f", env_file],
                                capture_output=True,
                                text=True,
                                timeout=600
                            )
                            if result.returncode == 0:
                                status.update(label="✅ 环境安装成功！", state="complete")
                                st.success("环境安装成功！请刷新页面确认状态。")
                            else:
                                status.update(label="❌ 环境安装失败", state="error")
                                st.error(f"安装失败: {result.stderr}")
                        except subprocess.TimeoutExpired:
                            status.update(label="❌ 安装超时", state="error")
                            st.error("安装超时，请手动运行: mamba env create -f " + env_file)
                        except FileNotFoundError:
                            status.update(label="❌ 未找到mamba", state="error")
                            st.error("未找到mamba命令，请确保已安装Mamba")
                        except Exception as e:
                            status.update(label="❌ 安装出错", state="error")
                            st.error(f"安装出错: {str(e)}")

    col1, col2 = st.columns([1, 1])

    with col1:
        st.markdown("### 📁 输入数据")

        input_dir = st.text_input(
            "📂 FASTQ文件目录",
            placeholder="/path/to/fastq_files",
            help="包含FASTQ文件的目录路径，程序会自动识别双端测序文件"
        )

        if input_dir and os.path.exists(input_dir):
            fastq_files = glob.glob(os.path.join(input_dir, "*.fastq.gz")) + \
                          glob.glob(os.path.join(input_dir, "*.fq.gz"))
            if fastq_files:
                st.success(f"✅ 发现 {len(fastq_files)} 个FASTQ文件")
                with st.expander("查看文件列表"):
                    for f in fastq_files[:10]:
                        st.caption(os.path.basename(f))
                    if len(fastq_files) > 10:
                        st.caption(f"... 还有 {len(fastq_files) - 10} 个文件")
            else:
                st.warning("⚠️ 未在目录中找到 .fastq.gz 或 .fq.gz 文件")
        elif input_dir:
            st.error(f"❌ 目录不存在: {input_dir}")

        genome_fasta_path = st.text_input(
            "🧬 参考基因组FASTA路径",
            placeholder="/path/to/reference.fasta",
            help="参考基因组FASTA文件的完整路径"
        )

        if genome_fasta_path and not os.path.exists(genome_fasta_path):
            st.error(f"❌ 文件不存在: {genome_fasta_path}")
        elif genome_fasta_path:
            st.success(f"✅ 已指定: {genome_fasta_path}")

        genome_index_dir = None
        genome_mode = st.radio(
            "🔧 基因组索引",
            options=["build", "existing"],
            format_func=lambda x: "🔨 构建索引" if x == "build" else "📂 使用已有索引",
            horizontal=True
        )

        if genome_mode == "existing":
            genome_index_dir = st.text_input(
                "📂 索引目录路径",
                placeholder="/path/to/hisat2_index" if aligner == "hisat2" else "/path/to/star_index",
                help="索引文件所在目录"
            )
            if genome_index_dir and not os.path.exists(genome_index_dir):
                st.error(f"❌ 索引目录不存在: {genome_index_dir}")
            elif genome_index_dir:
                st.success(f"✅ 已指定索引目录")
        else:
            if aligner == "star":
                st.info("将自动构建STAR索引（需要GTF文件，首次可能需要较长时间）")
            else:
                st.info("将自动构建基因组索引（首次可能需要较长时间）")

            genome = "custom"

        annotation_gtf_path = st.text_input(
            "📝 基因注释文件 (GTF/GFF3) 路径",
            placeholder="/path/to/annotation.gtf",
            help="用于定量分析和构建索引（STAR推荐上传）"
        )

        if annotation_gtf_path:
            if not os.path.exists(annotation_gtf_path):
                st.error(f"❌ 文件不存在: {annotation_gtf_path}")
            else:
                st.success(f"✅ 已指定: {annotation_gtf_path}")

    with col2:
        st.markdown("### ⚙️ 分析参数")
        threads = st.slider("线程数", 1, 32, 8)

        run_qc = st.checkbox("质量控制 (FastQC/FastP)", value=True)
        run_alignment = st.checkbox("序列比对 (HISAT2/STAR)", value=True)
        run_quantification = st.checkbox("定量分析 (featureCounts)", value=True)
        run_multiqc = st.checkbox("生成MultiQC报告", value=True)

        st.markdown("### 📋 高级选项")
        with st.expander("点击展开"):
            min_length = st.slider("最小reads长度 (FastP)", 20, 50, 50)
            quality_threshold = st.slider("质量阈值 (FastP)", 15, 40, 30)
            adapter_trimming = st.checkbox("自动检测并切除接头", value=True)

        output_dir = st.text_input(
            "📁 输出目录",
            placeholder="/path/to/output_results",
            help="分析结果输出的目录路径"
        )

        if not output_dir:
            output_dir = os.path.join(os.getcwd(), "results", f"rnaseq_{int(time.time())}")
        else:
            os.makedirs(output_dir, exist_ok=True)

    if st.button("🚀 开始RNA-seq分析", type="primary", use_container_width=True):
        if not input_dir:
            st.error("请输入FASTQ文件目录")
            return

        if not os.path.exists(input_dir):
            st.error(f"目录不存在: {input_dir}")
            return

        if genome_mode == "custom" and not genome_fasta_path:
            st.error("请输入参考基因组FASTA文件路径")
            return

        try:
            check_resp = httpx.get(f"{get_api_base()}/system/can_submit?threads={threads}", timeout=5)
            if check_resp.status_code == 200:
                check_data = check_resp.json()
                if not check_data.get("can_submit", True):
                    st.warning(f"⚠️ {check_data.get('message', '系统资源不足，请稍后再试')}")
                    if check_data.get("can_submit") is False:
                        st.info("您可以强制提交，但可能会影响任务执行速度")
        except:
            pass

        with st.spinner("正在分析，请稍候..."):
            try:
                import sys
                sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

                st.info(f"输出目录: {output_dir}")

                if aligner == "hisat2":
                    from workflows import RNASeqPipeline, RNASeqConfig
                    config = RNASeqConfig(
                        conda_env_path=conda_env_path,
                        input_dir=input_dir,
                        output_dir=output_dir,
                        reference_genome=genome,
                        reference_fasta=genome_fasta_path or "",
                        annotation_gtf=annotation_gtf_path or "",
                        genome_index_dir=genome_index_dir or "",
                        threads=threads,
                        min_length=min_length,
                        quality_threshold=quality_threshold,
                        adapter_trimming=adapter_trimming
                    )
                    pipeline = RNASeqPipeline(config)
                    pipeline_name = "HISAT2"
                else:
                    from workflows import STARPipeline, STARConfig
                    config = STARConfig(
                        conda_env_path=conda_env_path,
                        input_dir=input_dir,
                        output_dir=output_dir,
                        reference_fasta=genome_fasta_path or "",
                        annotation_gtf=annotation_gtf_path or "",
                        genome_index_dir=genome_index_dir or "",
                        threads=threads,
                        min_length=min_length,
                        quality_threshold=quality_threshold,
                        adapter_trimming=adapter_trimming
                    )
                    pipeline = STARPipeline(config)
                    pipeline_name = "STAR"

                env_status = pipeline.check_environment()
                status_cols = st.columns(3)
                for i, (tool, available) in enumerate(env_status.items()):
                    with status_cols[i % 3]:
                        if available:
                            st.success(f"✅ {tool}")
                        else:
                            st.warning(f"❌ {tool}")

                with st.spinner(f"运行{pipeline_name}分析流程..."):
                    result = pipeline.run_full_pipeline()

                if "error" in result:
                    st.error(result["error"])
                else:
                    st.success(f"✅ {pipeline_name} RNA-seq分析完成!")

                    summary = result.get("summary", {})
                    project_stats = summary.get("project_stats", {})

                    st.markdown("### � 分析概览")
                    overview_cols = st.columns(4)
                    with overview_cols[0]:
                        st.metric("样本数", project_stats.get("total_samples", 0))
                    with overview_cols[1]:
                        st.metric("总Reads数", f"{project_stats.get('total_reads', 0):,}")
                    with overview_cols[2]:
                        st.metric("总比对率", f"{project_stats.get('overall_mapping_rate', 0):.2f}%")
                    with overview_cols[3]:
                        st.metric("平均比对率", f"{project_stats.get('avg_mapping_rate', 0):.2f}%")

                    tabs = st.tabs(["📋 详细结果", "🧬 比对统计", "📈 定量结果"])

                    with tabs[0]:
                        st.json(result)

                    with tabs[1]:
                        samples_data = result.get("samples", {})
                        for sample_name, sample_data in samples_data.items():
                            with st.expander(f"📂 {sample_name}"):
                                mapping_stats = sample_data.get("mapping_stats", {})
                                if mapping_stats:
                                    m_cols = st.columns(3)
                                    with m_cols[0]:
                                        st.metric("Total Reads", f"{mapping_stats.get('total_reads', 0):,}")
                                    with m_cols[1]:
                                        st.metric("Uniquely Mapped", f"{mapping_stats.get('uniquely_mapped', 0):,}")
                                    with m_cols[2]:
                                        st.metric("Mapping Rate", f"{mapping_stats.get('mapping_rate', 0):.2f}%")
                                st.json(sample_data)

                    with tabs[2]:
                        quant_dir = os.path.join(output_dir, "quantification")
                        if os.path.exists(quant_dir):
                            st.success(f"定量结果保存在: {quant_dir}")
                        else:
                            st.info("未进行定量分析（需要提供GTF注释文件）")

                    multiqc_report = result.get("multiqc_report")
                    if multiqc_report and os.path.exists(multiqc_report):
                        st.markdown(f"📊 [查看MultiQC报告](file://{multiqc_report})")

            except Exception as e:
                st.error(f"分析失败: {str(e)}")
                import traceback
                st.code(traceback.format_exc())

    st.divider()
    st.markdown("""
    ### 📝 RNA-seq 分析流程说明

    1. **质量控制 (QC)**: 使用 FastQC 和 FastP 对原始数据进行质量评估和过滤
    2. **序列比对**: 可选择 HISAT2（快速高效）或 STAR（敏感度高，适合新物种）
    3. **定量分析**: 使用 featureCounts 对基因进行计数
    4. **报告生成**: 使用 MultiQC 汇总所有分析结果

    ### 🔧 环境要求

    - **HISAT2 环境**: `~/miniconda3/envs/rna-seq`
    - **STAR 环境**: `~/miniconda3/envs/star-rnaseq`

    ### 📊 比对工具对比

    | 工具 | 速度 | 敏感性 | 内存需求 | 适用场景 |
    |------|------|--------|----------|----------|
    | HISAT2 | 快 | 中等 | 低 | 常规分析，常规物种 |
    | STAR | 慢 | 高 | 高 | 新物种，复杂转录本 |
    """)


def render_tasks_page():
    st.header("📋 任务监控")

    col1, col2, col3 = st.columns([3, 1, 1])

    with col1:
        st.markdown("查看平台运行中的任务进度和历史记录")

    with col2:
        if st.button("🔄 刷新"):
            st.rerun()

    with col3:
        auto_refresh = st.checkbox("自动刷新(10s)", value=False)

    if auto_refresh:
        time.sleep(10)
        st.rerun()

    try:
        response = httpx.get(f"{get_api_base()}/tasks", timeout=10)
        if response.status_code == 200:
            data = response.json()
            tasks = data.get("tasks", [])
            stats = data.get("stats", {})

            st.markdown("### 📊 任务统计")
            stat_cols = st.columns(4)
            with stat_cols[0]:
                st.metric("总任务数", stats.get("total_tasks", 0))
            with stat_cols[1]:
                st.metric("运行中", stats.get("running_count", 0))
            with stat_cols[2]:
                st.metric("已完成", stats.get("by_status", {}).get("completed", 0))
            with stat_cols[3]:
                st.metric("失败", stats.get("by_status", {}).get("failed", 0))

            st.markdown("### 📋 任务列表")

            if not tasks:
                st.info("暂无任务，请先提交一个分析任务")
            else:
                filter_status = st.selectbox(
                    "筛选状态",
                    options=["all", "pending", "running", "completed", "failed", "cancelled"],
                    index=0
                )

                filtered_tasks = tasks
                if filter_status != "all":
                    filtered_tasks = [t for t in tasks if t.get("status") == filter_status]

                for task in filtered_tasks:
                    status = task.get("status", "unknown")
                    task_id = task.get("id", "")
                    task_name = task.get("name", "未命名任务")
                    task_type = task.get("task_type", "")
                    progress = task.get("progress", 0)
                    created_at = task.get("created_at", "")[:19] if task.get("created_at") else ""

                    status_emoji = {
                        "pending": "⏳",
                        "running": "🔄",
                        "completed": "✅",
                        "failed": "❌",
                        "cancelled": "🚫"
                    }.get(status, "❓")

                    with st.container(border=True):
                        col_task, col_action = st.columns([4, 1])

                        with col_task:
                            st.markdown(f"**{status_emoji} {task_name}**")
                            st.caption(f"ID: {task_id} | 类型: {task_type} | 创建: {created_at}")

                            progress_bar = st.progress(progress / 100 if progress else 0)

                            current_step = task.get("current_step", "")
                            if current_step:
                                st.caption(f"当前步骤: {current_step}")

                            steps = task.get("steps", [])
                            if steps:
                                with st.expander("查看详细步骤"):
                                    for step in steps:
                                        step_status = step.get("status", "pending")
                                        step_name = step.get("name", "未知")
                                        step_progress = step.get("progress", 0)
                                        step_msg = step.get("message", "")

                                        step_emoji = {
                                            "pending": "⏳",
                                            "running": "🔄",
                                            "completed": "✅",
                                            "failed": "❌"
                                        }.get(step_status, "❓")

                                        st.markdown(f"{step_emoji} **{step_name}** ({step_progress:.0f}%)")
                                        if step_msg:
                                            st.caption(f"   {step_msg}")

                        with col_action:
                            if status == "running":
                                if st.button("取消", key=f"cancel_{task_id}"):
                                    cancel_response = httpx.post(f"{get_api_base()}/tasks/{task_id}/cancel", timeout=5)
                                    if cancel_response.status_code == 200:
                                        st.success("已取消")
                                        st.rerun()

                            if status in ["completed", "failed", "cancelled"]:
                                if st.button("删除", key=f"delete_{task_id}"):
                                    delete_response = httpx.delete(f"{get_api_base()}/tasks/{task_id}", timeout=5)
                                    if delete_response.status_code == 200:
                                        st.success("已删除")
                                        st.rerun()

                            if status == "completed" and task.get("result"):
                                if st.button("查看结果", key=f"view_{task_id}"):
                                    st.session_state.view_task_id = task_id
                                    st.rerun()

        else:
            st.error(f"获取任务列表失败: {response.status_code}")

    except Exception as e:
        st.error(f"连接失败: {str(e)}")
        st.info("请确保后端服务正在运行")


def render_analysis_page():
    st.header("🔬 生信分析")

    with st.container():
        try:
            resp = httpx.get(f"{get_api_base()}/system/resources", timeout=5)
            if resp.status_code == 200:
                data = resp.json()

                cpu_pct = data.get('cpu_percent', 0)
                mem_pct = data.get('memory_percent', 0)
                mem_used = data.get('memory_used_gb', 0)
                mem_total = data.get('memory_total_gb', 0)
                threads_used = data.get('threads_used', 0)
                threads_total = data.get('threads_total', 0)
                load = data.get('load_average', [0, 0, 0])
                io_read = data.get('disk_io_read_mb', 0)
                io_write = data.get('disk_io_write_mb', 0)

                col1, col2, col3, col4 = st.columns(4)

                with col1:
                    st.metric("CPU", f"{cpu_pct:.1f}%", f"线程: {threads_used}/{threads_total}")
                with col2:
                    st.metric("内存", f"{mem_pct:.1f}%", f"{mem_used:.1f}/{mem_total:.0f} GB")
                with col3:
                    st.metric("系统负载", f"{load[0]:.2f}", f"1m/5m/15m")
                with col4:
                    io_status = "📖{:.1f} 📝{:.1f} MB/s".format(io_read, io_write)
                    if cpu_pct >= 90 or mem_pct >= 90:
                        st.error(f"⚠️ 系统繁忙\n{io_status}")
                    elif cpu_pct >= 80 or mem_pct >= 80:
                        st.warning(f"⚠️ 资源紧张\n{io_status}")
                    else:
                        st.success(f"✅ 资源充足\n{io_status}")
        except:
            pass

    st.divider()

    col1, col2 = st.columns([1, 1])

    with col1:
        analysis_type = st.selectbox(
            "分析类型",
            options=["sequence", "rnaseq"],
            format_func=lambda x: {
                "sequence": "🧬 序列分析",
                "rnaseq": "📊 RNA-seq分析"
            }.get(x, x)
        )

    if analysis_type == "rnaseq":
        render_rnaseq_page()
        return

    with col1:
        data_type = st.selectbox(
            "数据类型",
            options=["nucleotide", "protein", "fastq", "fasta", "vcf"],
            format_func=lambda x: {
                "nucleotide": "🧬 核酸序列",
                "protein": "🔷 蛋白序列",
                "fastq": "📊 FASTQ文件",
                "fasta": "📄 FASTA文件",
                "vcf": "🧪 VCF文件"
            }.get(x, x)
        )

        sequence_input = st.text_area(
            "输入序列或数据",
            placeholder=">gene_1\nATCGATCGATCG...",
            height=200,
            help="输入FASTA格式的序列或直接粘贴原始序列"
        )

        uploaded_file = st.file_uploader(
            "或上传文件",
            type=['fasta', 'fastq', 'fa', 'fq', 'vcf', 'txt'],
            help="支持FASTA, FASTQ, VCF等格式"
        )

        if uploaded_file is not None:
            content = uploaded_file.getvalue().decode('utf-8')
            if sequence_input:
                sequence_input = sequence_input + "\n" + content
            else:
                sequence_input = content

    with col2:
        objective = st.text_area(
            "分析目标",
            placeholder="帮我分析这段序列的功能，找到它的同源基因，并搜索相关文献",
            height=200,
            help="用自然语言描述您的分析需求"
        )

        advanced_exp = st.expander("⚡ 高级选项")
        with advanced_exp:
            max_iterations = st.slider("最大迭代次数", 1, 20, 10)
            top_k_papers = st.slider("文献搜索数量", 5, 30, 10)
            species = st.selectbox("参考物种", ["human", "mouse", "rat", "zebrafish", "drosophila", "arabidopsis", "all"])

        if st.button("🚀 开始分析", type="primary", use_container_width=True):
            if not sequence_input:
                st.error("请输入序列或上传文件")
            elif not objective:
                st.error("请输入分析目标")
            else:
                with st.spinner("分析中，请稍候..."):
                    result = submit_analysis(data_type, sequence_input, objective)

                    if "error" in result:
                        st.error(result["error"])
                    elif "task_id" in result:
                        st.session_state.current_task_id = result["task_id"]
                        st.success("分析任务已提交!")
                        st.rerun()

    st.divider()

    if 'current_task_id' in st.session_state:
        st.subheader("📊 分析结果")

        result = get_analysis_result(st.session_state.current_task_id)

        if result:
            if result.get('status') == 'completed':
                st.success("✅ 分析完成!")

                tabs = st.tabs(["📋 结果摘要", "🧬 同源基因", "📚 文献推荐", "📄 报告"])

                with tabs[0]:
                    st.json(result.get('analysis_result', {}))

                with tabs[1]:
                    orthologs = result.get('orthologs', [])
                    if orthologs:
                        for orth in orthologs:
                            with st.expander(f"{orth.get('gene_name', 'Unknown')}"):
                                st.write(f"**物种**: {orth.get('species', 'N/A')}")
                                st.write(f"**相似度**: {orth.get('identity', 'N/A')}%")
                                st.write(f"**功能**: {orth.get('function', 'N/A')}")
                    else:
                        st.info("未找到同源基因")

                with tabs[2]:
                    papers = result.get('papers', [])
                    if papers:
                        for i, paper in enumerate(papers[:top_k_papers]):
                            with st.expander(f"📄 {paper.get('title', 'Untitled')}"):
                                st.write(f"**作者**: {paper.get('authors', 'N/A')}")
                                st.write(f"**期刊**: {paper.get('journal', 'N/A')}")
                                st.write(f"**年份**: {paper.get('year', 'N/A')}")
                                st.write(f"**摘要**: {paper.get('abstract', 'N/A')[:300]}...")
                    else:
                        st.info("未找到相关文献")

                with tabs[3]:
                    st.info("报告生成功能开发中...")

            elif result.get('status') == 'failed':
                st.error(f"分析失败: {result.get('error', 'Unknown error')}")
            else:
                st.info(f"⏳ 分析中... ({result.get('progress', '0%')})")
                time.sleep(2)
                st.rerun()
        else:
            st.warning("正在获取结果...")


def render_history_page():
    st.header("📜 历史记录")

    history = st.session_state.analysis_history

    if not history:
        st.info("暂无历史记录")
    else:
        for item in reversed(history):
            with st.container(border=True):
                st.write(f"**时间**: {item.get('timestamp', 'N/A')}")
                st.write(f"**数据类型**: {item.get('data_type', 'N/A')}")
                st.write(f"**目标**: {item.get('objective', 'N/A')[:100]}...")

                if st.button("查看", key=f"history_{item.get('id')}"):
                    st.session_state.current_task_id = item.get('task_id')
                    st.rerun()


def render_sidebar_system_monitor():
    with st.expander("💻 系统资源监控", expanded=True):
        try:
            response = httpx.get(f"{get_api_base()}/system/resources", timeout=5)
            if response.status_code == 200:
                data = response.json()

                cpu_col1, cpu_col2 = st.columns(2)
                with cpu_col1:
                    cpu_percent = data.get('cpu_percent', 0)
                    color = "normal" if cpu_percent < 80 else "inverse" if cpu_percent < 90 else "off"
                    st.metric("CPU", f"{cpu_percent:.1f}%", delta=None)
                with cpu_col2:
                    st.metric("核心数", f"{data.get('cpu_count', 0)}/{data.get('cpu_count_logical', 0)}")

                mem_col1, mem_col2 = st.columns(2)
                with mem_col1:
                    mem_percent = data.get('memory_percent', 0)
                    st.metric("内存", f"{mem_percent:.1f}%")
                with mem_col2:
                    st.metric("内存", f"{data.get('memory_used_gb', 0):.1f}/{data.get('memory_total_gb', 0):.0f}GB")

                load = data.get('load_average', [0, 0, 0])
                st.caption(f"系统负载: {load[0]:.2f} (1m) / {load[1]:.2f} (5m) / {load[2]:.2f} (15m)")

                io_col1, io_col2 = st.columns(2)
                with io_col1:
                    st.caption(f"📖 IO: {data.get('disk_io_read_mb', 0):.1f} MB/s")
                with io_col2:
                    st.caption(f"📝 IO: {data.get('disk_io_write_mb', 0):.1f} MB/s")

                cpu_percent = data.get('cpu_percent', 0)
                mem_percent = data.get('memory_percent', 0)

                if cpu_percent >= 90 or mem_percent >= 90:
                    st.error("⚠️ 系统繁忙，建议稍后再提交任务")
                elif cpu_percent >= 80 or mem_percent >= 80:
                    st.warning("⚠️ 系统资源紧张")
                else:
                    st.success("✅ 资源充足")

            else:
                st.warning("无法获取系统资源信息")
        except Exception as e:
            st.warning(f"资源监控暂不可用")


def main():
    st.set_page_config(
        page_title="Bioinfo Lackey",
        page_icon="🐕",
        layout="wide",
        initial_sidebar_state="expanded"
    )

    init_session_state()

    st.title("🐕 Bioinfo Lackey (生信狗腿子)")
    st.caption("做最懂你的生信分析狗腿子")

    with st.sidebar:
        st.title("🐕 Bioinfo Lackey")

        st.subheader("⚙️ API 服务配置")

        api_base_input = st.text_input(
            "API 地址",
            value=st.session_state.get('api_base', "http://localhost:8765/api").replace("/api", ""),
            placeholder="http://localhost:8765",
            help="后端 API 服务的地址"
        )

        if api_base_input and not api_base_input.endswith("/api"):
            api_base_input = api_base_input + "/api"

        if api_base_input != st.session_state.get('api_base'):
            st.session_state.api_base = api_base_input
            st.rerun()

        st.divider()

        if check_server_health():
            st.success("✅ 服务连接正常")
        else:
            st.error("❌ 服务未连接")
            st.caption("请在终端启动后端服务:")
            st.code("uvicorn src.interface.api:app --port 8765", language="bash")

        st.divider()

        page = st.radio(
            "选择功能",
            options=["analysis", "tasks", "literature", "species", "settings", "history"],
            format_func=lambda x: {
                "analysis": "🔬 生信分析",
                "tasks": "📋 任务监控",
                "literature": "📚 基因/通路综述",
                "species": "🧬 物种综述",
                "settings": "⚙️ 管理API配置",
                "history": "📜 历史记录"
            }[x],
            label_visibility="collapsed"
        )

    if page == "analysis":
        render_analysis_page()
    elif page == "tasks":
        render_tasks_page()
    elif page == "species":
        render_species_literature_page()
    elif page == "literature":
        render_literature_page()
    elif page == "settings":
        render_settings_page()
    elif page == "history":
        render_history_page()


def render_literature_page():
    st.header("📚 基因文献综述生成")

    col1, col2 = st.columns([1, 1])

    with col1:
        st.markdown("### 🔍 输入查询信息")

        search_type = st.radio(
            "选择类型",
            options=["gene", "pathway"],
            format_func=lambda x: "🧬 单基因" if x == "gene" else "🛤️ 通路",
            horizontal=True
        )

        species_category = st.radio(
            "🧫 物种大类",
            options=["all", "plant", "animal", "bacteria", "fungi", "custom"],
            format_func=lambda x: {
                "all": "🌐 所有物种",
                "plant": "🌿 植物",
                "animal": "� 动物",
                "bacteria": "🦠 细菌",
                "fungi": "🍄 真菌",
                "custom": "✏️ 自定义"
            }.get(x, x),
            horizontal=True
        )

        custom_species = None
        if species_category == "custom":
            custom_species = st.text_input(
                "🔍 自定义物种",
                placeholder="例如: Arabidopsis thaliana, Oryza sativa",
                help="输入具体的物种学名"
            )

        species_data = {
            "category": species_category,
            "custom": custom_species
        }

        if search_type == "gene":
            placeholder = "例如: TP53, BRCA1, EGFR"
            help_text = "输入要查询的基因名称"
            label = "基因名"
        else:
            placeholder = "例如: PI3K/AKT, MAPK, Apoptosis"
            help_text = "输入要查询的通路名称"
            label = "通路名"

        search_name = st.text_input(
            label,
            placeholder=placeholder,
            help=help_text
        )

        st.markdown("**📅 搜索时间线：**")
        st.caption("1. Early History (1900-1999)")
        st.caption("2. 2000s (2000-2009)")
        st.caption("3. 2010s (2010-2019)")
        st.caption("4. 2020s (2020-2026)")
        st.caption("5. 综合生成最终综述")

        st.info("📚 仅搜索英文文献 (English Literature Only)")

        if st.button("📝 生成综述", type="primary", use_container_width=True):
            if not search_name:
                st.error(f"请输入{'基因名' if search_type == 'gene' else '通路名'}")
                return

            if not check_server_health():
                st.error("后端服务未连接，请检查API配置")
                return

            progress_bar = st.progress(0)
            status_text = st.empty()

            try:
                status_text.text("🔍 搜索上世纪文献 (1900-1999)...")
                progress_bar.progress(10)

                response = httpx.post(
                    f"{get_api_base()}/literature/review",
                    json={"gene_name": search_name, "search_type": search_type, "species_data": species_data},
                    timeout=600
                )

                progress_bar.progress(100)

                if response.status_code == 200:
                    result = response.json()
                    if result.get("status") == "success":
                        st.session_state.last_review = result
                        status_text.text("✅ 综述生成完成!")
                        st.success(f"✅ {search_name} 综述生成成功!")
                    else:
                        st.error(f"生成失败: {result.get('message', '未知错误')}")
                else:
                    st.error(f"请求失败: {response.status_code}")

            except Exception as e:
                progress_bar.empty()
                st.error(f"生成失败: {str(e)}")

        st.markdown("---")
        st.markdown("### 📚 历史综述")

        try:
            resp = httpx.get(f"{get_api_base()}/literature/reviews", timeout=10)
            if resp.status_code == 200:
                data = resp.json()
                reviews = data.get("reviews", [])
                if reviews:
                    st.markdown("**历史综述：**")

                    page_size = 10
                    total_pages = (len(reviews) + page_size - 1) // page_size

                    if "review_page" not in st.session_state:
                        st.session_state.review_page = 1

                    page = st.session_state.review_page

                    start_idx = (page - 1) * page_size
                    end_idx = start_idx + page_size
                    page_reviews = reviews[start_idx:end_idx]

                    for review in page_reviews:
                        review_name = review['name']
                        review_url = f"http://localhost:8765/review/{review_name}"
                        st.markdown(f'<a href="{review_url}" target="_blank">📄 {review_name}</a>', unsafe_allow_html=True)
                        st.caption(f"   创建: {review['created_at'][:19]}")

                    if total_pages > 1:
                        page_numbers = list(range(1, total_pages + 1))
                        st.markdown("---")
                        col_prev, col_next = st.columns([1, 4])

                        with col_prev:
                            if page > 1:
                                if st.button("⬅️ 上一页", key="prev_page", use_container_width=True):
                                    st.session_state.review_page = page - 1
                                    st.rerun()

                        st.markdown(f"**第 {page} / {total_pages} 页**")

                        with col_next:
                            if page < total_pages:
                                if st.button("下一页 ➡️", key="next_page", use_container_width=True):
                                    st.session_state.review_page = page + 1
                                    st.rerun()

                        page_cols = st.columns(min(total_pages, 10))
                        for i, p in enumerate(page_numbers[:10]):
                            with page_cols[i]:
                                if st.button(str(p), key=f"page_{p}", use_container_width=True):
                                    st.session_state.review_page = p
                                    st.rerun()
                else:
                    st.info("暂无历史综述")
        except Exception as e:
            st.warning(f"无法加载历史综述: {str(e)}")

    with col2:
        st.markdown("### 📖 综述内容")

        if "last_review" in st.session_state and st.session_state.last_review:
            review_data = st.session_state.last_review
            markdown_content = review_data.get("markdown", "")

            if markdown_content:
                st.markdown(markdown_content)

                gene = review_data.get("gene_name", "")
                file_path = review_data.get("file_path", "")

                st.divider()
                col_save, col_new = st.columns([1, 1])
                with col_save:
                    if file_path:
                        st.info(f"📁 已保存至: {file_path}")
                with col_new:
                    if st.button("🆕 新综述"):
                        st.session_state.last_review = None
                        st.rerun()
        else:
            st.info("👈 请在左侧输入基因名并点击「生成综述」")

            st.markdown("""
            ### 使用说明

            1. 在左侧输入要查询的基因名（如 TP53、BRCA1、EGFR 等）
            2. 点击「生成综述」按钮
            3. 等待大模型生成文献综述（约10-30秒）
            4. 综述内容将显示在此页面

            ### 功能特点

            - 📝 自动搜索相关文献信息
            - 🤖 基于大语言模型生成综述
            - 💾 自动保存到本地
            - 📖 支持Markdown格式展示
            """)


def render_species_literature_page():
    st.header("🧬 分类群文献综述生成")

    col1, col2 = st.columns([1, 1])

    with col1:
        st.subheader("📝 输入参数")

        species_name = st.text_input(
            "🧫 分类群名称",
            placeholder="例如: 水稻、Oryza sativa、菊科、Asteraceae、族 tribe",
            help="支持物种、属、科、族等分类级别"
        )

        if st.session_state.get("species_latin_name"):
            rank_type_display = st.session_state.get("species_rank_type", "species")
            rank_icons = {
                "species": "🧬",
                "genus": "🌿",
                "family": "📚",
                "tribe": "👥",
                "order": "🔗",
                "class": "📦",
                "phylum": "🏛️",
                "kingdom": "🌍"
            }
            icon = rank_icons.get(rank_type_display, "🧬")
            st.success(f"{icon} {rank_type_display.capitalize()}: {st.session_state.species_latin_name}")

        research_focus_container = st.container()

        with research_focus_container:
            st.markdown("**🎯 研究方向（可选）**")
            st.caption("输入特定的研究子方向，逗号分隔")

            custom_focus = st.text_area(
                "自定义研究子方向",
                placeholder="例如: 抗逆性, 发育调控, 代谢途径 (留空则自动凝练研究方向)",
                height=80,
                key="species_custom_focus"
            )

        col_btn1, col_btn2 = st.columns(2)
        with col_btn1:
            extract_clicked = st.button("🔍 凝练研究方向", key="extract_focus", type="secondary", use_container_width=True)
            if extract_clicked:
                if species_name:
                    with st.spinner("正在分析文献凝练研究方向..."):
                        try:
                            resp = httpx.post(
                                f"{get_api_base()}/species/research-focus",
                                json={"species_name": species_name},
                                timeout=90
                            )
                            if resp.status_code == 200:
                                data = resp.json()
                                st.session_state.species_focus = data.get("research_focus", [])
                                st.session_state.species_latin_name = data.get("latin_name", species_name)
                                st.session_state.species_rank_type = data.get("rank_type", "species")
                                st.rerun()
                            else:
                                st.error("凝练失败，请重试")
                        except Exception as e:
                            st.error(f"凝练失败: {str(e)}")
                else:
                    st.warning("请先输入物种名称")

        with col_btn2:
            generate_btn = st.button("📚 生成综述", key="generate_species_review", type="primary", use_container_width=True)

        saved_species_name = st.session_state.get("last_species_name", "")
        if not saved_species_name and species_name:
            saved_species_name = species_name
        
        if saved_species_name:
            try:
                check_url = f"{get_api_base()}/literature/check-stored/{saved_species_name}"
                check_resp = httpx.get(check_url, timeout=10)
                if check_resp.status_code == 200:
                    check_data = check_resp.json()
                    if check_data.get("has_stored"):
                        stored_article_count = check_data.get("article_count", 0)
                        if stored_article_count > 0:
                            st.session_state.stored_literature_info = {
                                "species_name": saved_species_name,
                                "article_count": stored_article_count
                            }
            except:
                pass

        if st.session_state.get("stored_literature_info"):
            stored_info = st.session_state.stored_literature_info
            if not generate_btn:
                st.info(f"📚 发现已检索的文献: {stored_info['species_name']} ({stored_info['article_count']}篇有摘要)")
                col_yes, col_no = st.columns(2)
                with col_yes:
                    if st.button("🔄 复用已有文献生成综述", key="use_stored_lit_btn"):
                        generate_btn = True
                        st.session_state.use_stored_literature = True
                with col_no:
                    if st.button("🆕 重新检索", key="new_search_btn"):
                        st.session_state.stored_literature_info = None
                        st.session_state.use_stored_literature = False
                        st.rerun()

        if st.session_state.get("species_focus"):
            st.markdown("**📋 基于文献的分析建议：**")
            for i, focus in enumerate(st.session_state.species_focus, 1):
                st.markdown(f"{i}. **{focus}**")

        st.markdown("---")
        st.markdown("### 📚 历史综述")

        try:
            resp = httpx.get(f"{get_api_base()}/literature/species-reviews", timeout=10)
            if resp.status_code == 200:
                data = resp.json()
                reviews = data.get("reviews", [])
                if reviews:
                    st.markdown("**历史物种综述：**")

                    for review in reviews[:10]:
                        review_name = review['name']
                        review_url = f"http://localhost:8765/species-review/{review_name}"
                        st.markdown(f'<a href="{review_url}" target="_blank">📄 {review_name}</a>', unsafe_allow_html=True)
                        st.caption(f"   创建: {review['created_at'][:19]}")
                else:
                    st.info("暂无历史综述")
        except Exception as e:
            st.warning(f"无法加载历史综述: {str(e)}")

    with col2:
        st.subheader("📖 综述内容")

        use_stored = st.session_state.get("use_stored_literature", False)
        current_species = species_name

        if use_stored and current_species:
            st.session_state.use_stored_literature = False
            progress_bar = st.progress(0)
            status_text = st.empty()
            status_text.text("正在使用已有文献生成综述...")
            progress_bar.progress(20)
            
            retry_resp = httpx.post(
                f"{get_api_base()}/literature/retry-by-species/{current_species}",
                timeout=30
            )
            if retry_resp.status_code == 200:
                retry_data = retry_resp.json()
                task_id = retry_data.get("task_id")
                st.session_state.current_species_task_id = task_id
                
                progress_bar.progress(50)
                status_text.text("正在等待综述生成...")
                
                while True:
                    time.sleep(1.5)
                    try:
                        progress_resp = httpx.get(
                            f"{get_api_base()}/progress/{task_id}",
                            timeout=10
                        )
                        if progress_resp.status_code == 200:
                            progress_data = progress_resp.json()
                            stage = progress_data.get("stage", "")
                            message = progress_data.get("message", "")
                            percent = progress_data.get("percent", 0)
                            
                            status_text.text(f"{stage}: {message}")
                            new_progress = min(50 + int(percent * 0.5), 95)
                            progress_bar.progress(new_progress)
                            
                            if progress_data.get("status") == "not_found":
                                st.error("任务未找到")
                                break
                            elif progress_data.get("status") == "error":
                                st.error(message)
                                break
                            elif stage.find("完成") >= 0:
                                break
                    except:
                        break
                    
                    if new_progress >= 95:
                        time.sleep(1.5)
                        progress_resp = httpx.get(
                            f"{get_api_base()}/progress/{task_id}",
                            timeout=10
                        )
                        if progress_resp.status_code == 200:
                            latest_data = progress_resp.json()
                            if latest_data.get("stage", "").find("完成") >= 0:
                                break
                
                progress_bar.progress(98)
                status_text.text("正在获取结果...")
                
                result_resp = httpx.get(
                    f"{get_api_base()}/literature/species-review-result/{task_id}",
                    timeout=30
                )
                
                if result_resp.status_code == 200:
                    result_data = result_resp.json()
                    review_content = result_data.get("content", "")
                    
                    if review_content:
                        st.session_state.species_review_content = review_content
                        
                        output_dir = os.path.join(
                            os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
                            "data", "literature_reviews"
                        )
                        os.makedirs(output_dir, exist_ok=True)
                        
                        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                        latin_name = st.session_state.get("species_latin_name", species_name)
                        safe_name = latin_name.replace("/", "_").replace("\\", "_").replace(" ", "_")
                        filename = f"Species_{safe_name}_{timestamp}.md"
                        filepath = os.path.join(output_dir, filename)
                        
                        with open(filepath, 'w', encoding='utf-8') as f:
                            f.write(review_content)
                        
                        progress_bar.progress(100)
                        status_text.text("完成！")
                        st.success(f"✅ 综述已保存至: `{filename}`")
                        st.markdown(review_content)
                    else:
                        st.error("生成内容为空")
                else:
                    st.error(f"获取结果失败: {result_resp.status_code}")
            else:
                st.error(f"使用已有文献失败: {retry_resp.status_code}")
        
        elif generate_btn and species_name:
                progress_bar = st.progress(0)
                status_text = st.empty()
                current_progress = 0

                try:
                    request_data = {
                        "species_name": species_name,
                        "custom_focus": custom_focus if custom_focus.strip() else None
                    }

                    status_text.text("正在启动任务...")
                    progress_bar.progress(5)
                    current_progress = 5

                    response = httpx.post(
                        f"{get_api_base()}/literature/species-review",
                        json=request_data,
                        timeout=30
                    )

                    if response.status_code == 200:
                        data = response.json()
                        task_id = data.get("task_id")

                        if task_id:
                            status_text.text("正在检索文献，请耐心等待...")
                            progress_bar.progress(10)
                            current_progress = 10

                            while True:
                                time.sleep(1.5)
                                try:
                                    progress_resp = httpx.get(
                                        f"{get_api_base()}/progress/{task_id}",
                                        timeout=10
                                    )
                                    if progress_resp.status_code == 200:
                                        progress_data = progress_resp.json()
                                        stage = progress_data.get("stage", "")
                                        message = progress_data.get("message", "")
                                        percent = progress_data.get("percent", 0)

                                        status_text.text(f"{stage}: {message}")
                                        new_progress = min(10 + int(percent * 0.8), 95)
                                        progress_bar.progress(new_progress)
                                        current_progress = new_progress

                                        if progress_data.get("status") == "not_found":
                                            break
                                        elif progress_data.get("status") == "error":
                                            st.error(message)
                                            break
                                        elif progress_data.get("stage", "").find("完成") >= 0:
                                            break
                                except:
                                    break

                                if current_progress >= 95:
                                    time.sleep(1.5)
                                    progress_resp = httpx.get(
                                        f"{get_api_base()}/progress/{task_id}",
                                        timeout=10
                                    )
                                    if progress_resp.status_code == 200:
                                        latest_data = progress_resp.json()
                                        if latest_data.get("stage", "").find("完成") >= 0:
                                            break

                        status_text.text("正在获取结果...")
                        progress_bar.progress(98)
                        current_progress = 98

                        result_resp = httpx.get(
                            f"{get_api_base()}/literature/species-review-result/{task_id}",
                            timeout=30
                        )

                        if result_resp.status_code == 200:
                            result_data = result_resp.json()
                            review_content = result_data.get("content", "")

                            if review_content:
                                st.session_state.species_review_content = review_content

                                output_dir = os.path.join(
                                    os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
                                    "data", "literature_reviews"
                                )
                                os.makedirs(output_dir, exist_ok=True)

                                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                                latin_name = st.session_state.get("species_latin_name", species_name)
                                safe_name = latin_name.replace("/", "_").replace("\\", "_").replace(" ", "_")
                                filename = f"Species_{safe_name}_{timestamp}.md"
                                filepath = os.path.join(output_dir, filename)

                                with open(filepath, 'w', encoding='utf-8') as f:
                                    f.write(review_content)

                                progress_bar.progress(100)
                                status_text.text("完成！")
                                st.success(f"✅ 综述已保存至: `{filename}`")

                                st.markdown(review_content)
                            else:
                                st.error("生成内容为空")
                        else:
                            st.error(f"获取结果失败: {result_resp.status_code}")
                    elif response.status_code != 200:
                        st.error(f"生成失败: {response.status_code}")
                except Exception as e:
                    st.error(f"生成失败: {str(e)}")
                
                if st.session_state.get("current_species_task_id"):
                    st.warning("文献检索已完成，但综述生成超时。是否使用已检索的文献重试？")
                    if st.button("🔄 使用已有文献重试生成综述", key="retry_review_btn"):
                        retry_task_id = st.session_state.current_species_task_id
                        with st.spinner("正在提交重试任务..."):
                            try:
                                retry_resp = httpx.post(
                                    f"{get_api_base()}/literature/retry-review/{retry_task_id}",
                                    timeout=30
                                )
                                if retry_resp.status_code == 200:
                                    retry_data = retry_resp.json()
                                    new_task_id = retry_data.get("task_id")
                                    st.session_state.current_species_task_id = new_task_id
                                    st.rerun()
                                else:
                                    st.error(f"重试失败: {retry_resp.status_code}")
                            except Exception as retry_err:
                                st.error(f"重试请求失败: {str(retry_err)}")
        elif st.session_state.get("species_review_content"):
            st.markdown(st.session_state.species_review_content)
        else:
            st.info("👈 请在左侧输入物种名并点击「生成综述」")

            st.markdown("""
            ### 使用说明

            1. 输入要查询的物种名称（如 水稻、Oryza sativa）
            2. 可选择输入特定研究子方向（留空则自动分析）
            3. 点击「凝练研究方向」获取建议
            4. 点击「生成综述」按钮
            5. 等待大模型生成文献综述

            ### 功能特点

            - 🧬 自动分析物种主要研究领域
            - 📝 凝练4-6个核心研究方向
            - 🤖 基于大语言模型生成综述
            - 💾 自动保存到本地
            """)


if __name__ == "__main__":
    main()