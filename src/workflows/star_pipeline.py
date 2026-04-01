import os
import subprocess
import json
import shutil
from pathlib import Path
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from datetime import datetime
import glob
import re


def create_analysis_reports(summary: Dict[str, Any], output_dir: str) -> Dict[str, str]:
    import sys
    from pathlib import Path

    project_root = Path(__file__).parent.parent
    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))

    from utils.report_generator import generate_markdown_report, generate_html_report

    md_file = generate_markdown_report(summary, output_dir)
    html_file = generate_html_report(summary, output_dir)
    return {"markdown": md_file, "html": html_file}


@dataclass
class MappingStats:
    total_reads: int = 0
    uniquely_mapped: int = 0
    multi_mapped: int = 0
    unmapped: int = 0
    mapping_rate: float = 0.0
    uniquely_mapped_rate: float = 0.0
    avg_depth: float = 0.0
    genome_size: int = 0


@dataclass
class SampleResult:
    sample_name: str
    input_files: List[str] = field(default_factory=list)
    mapping_stats: Optional[MappingStats] = None
    qc_status: str = "pending"
    alignment_status: str = "pending"
    quantification_status: str = "pending"
    output_files: Dict[str, str] = field(default_factory=dict)


@dataclass
class STARConfig:
    conda_env_path: str = "$HOME/miniconda3/envs/star-rnaseq"
    input_dir: str = ""
    output_dir: str = ""
    reference_fasta: str = ""
    annotation_gtf: str = ""
    genome_index_dir: str = ""
    threads: int = 8
    min_length: int = 50
    quality_threshold: int = 30
    adapter_trimming: bool = True
    sample_pattern: str = "*_R{1,2}.fastq.gz"
    overwrite: bool = False


class CondaRunner:
    def __init__(self, env_path: str):
        self.env_path = env_path.replace("$HOME", os.path.expanduser("~"))

    def run(self, command: str, cwd: str = None, capture_output: bool = True) -> subprocess.CompletedProcess:
        full_cmd = f"source ~/.bashrc && mamba run -p {self.env_path} {command}"
        result = subprocess.run(
            full_cmd,
            shell=True,
            executable="/bin/bash",
            cwd=cwd,
            capture_output=capture_output,
            text=True
        )
        return result

    def check_tool(self, tool_name: str) -> bool:
        result = self.run(f"{tool_name} --version")
        return result.returncode == 0


class STARPipeline:
    def __init__(self, config: STARConfig = None):
        self.config = config or STARConfig()
        self.conda_runner = CondaRunner(self.config.conda_env_path)
        self.samples: Dict[str, SampleResult] = {}
        self.project_stats: Dict[str, Any] = {}

    def check_environment(self) -> Dict[str, bool]:
        tools = ["fastqc", "fastp", "STAR", "samtools", "featureCounts", "multiqc"]
        status = {}
        for tool in tools:
            status[tool] = self.conda_runner.check_tool(tool)
        return status

    def validate_inputs(self) -> tuple[bool, str]:
        if not self.config.input_dir:
            return False, "输入目录不能为空"

        if not os.path.exists(self.config.input_dir):
            return False, f"输入目录不存在: {self.config.input_dir}"

        if not self.config.reference_fasta and not self.config.genome_index_dir:
            return False, "必须提供参考基因组FASTA或索引目录"

        if self.config.reference_fasta and not os.path.exists(self.config.reference_fasta):
            return False, f"参考基因组文件不存在: {self.config.reference_fasta}"

        if self.config.annotation_gtf and not os.path.exists(self.config.annotation_gtf):
            return False, f"注释文件不存在: {self.config.annotation_gtf}"

        return True, "验证通过"

    def create_output_structure(self) -> bool:
        try:
            os.makedirs(self.config.output_dir, exist_ok=True)

            for subdir in ["qc", "fastp", "alignment", "quantification", "multiqc", "logs"]:
                os.makedirs(os.path.join(self.config.output_dir, subdir), exist_ok=True)

            os.makedirs(os.path.join(self.config.output_dir, "samples"), exist_ok=True)

            return True
        except Exception as e:
            return False

    def detect_samples(self) -> Dict[str, SampleResult]:
        samples = {}

        patterns = ["*_R1.fastq.gz", "*_R2.fastq.gz", "*_1.fastq.gz", "*_2.fastq.gz",
                    "*_R1.fq.gz", "*_R2.fq.gz", "*_1.fq.gz", "*_2.fq.gz"]

        r1_files = set()
        for pattern in patterns[:6:2]:
            r1_files.update(glob.glob(os.path.join(self.config.input_dir, pattern)))

        for r1_file in r1_files:
            basename = os.path.basename(r1_file)

            sample_name = basename.replace("_R1.fastq.gz", "").replace("_R2.fastq.gz", "")
            sample_name = sample_name.replace("_1.fastq.gz", "").replace("_2.fastq.gz", "")
            sample_name = sample_name.replace("_R1.fq.gz", "").replace("_R2.fq.gz", "")
            sample_name = sample_name.replace("_1.fq.gz", "").replace("_2.fq.gz", "")

            r2_file = r1_file.replace("_R1.", "_R2.").replace("_1.", "_2.")

            if not os.path.exists(r2_file):
                r2_file = None

            sample_dir = os.path.join(self.config.output_dir, "samples", sample_name)
            os.makedirs(sample_dir, exist_ok=True)

            files = [r1_file]
            if r2_file:
                files.append(r2_file)

            samples[sample_name] = SampleResult(
                sample_name=sample_name,
                input_files=files,
                output_files={
                    "sample_dir": sample_dir,
                    "bam": os.path.join(sample_dir, "Aligned.sortedByCoord.out.bam"),
                    "quant": os.path.join(sample_dir, "ReadsPerGene.out.tab")
                }
            )

        return samples

    def run_qc_for_sample(self, sample: SampleResult) -> tuple[bool, Dict]:
        sample_dir = sample.output_files["sample_dir"]
        qc_dir = os.path.join(self.config.output_dir, "qc", sample.sample_name)
        fastp_dir = os.path.join(self.config.output_dir, "fastp", sample.sample_name)
        os.makedirs(qc_dir, exist_ok=True)
        os.makedirs(fastp_dir, exist_ok=True)

        r1_file = sample.input_files[0]
        r2_file = sample.input_files[1] if len(sample.input_files) > 1 else None

        fastqc_cmd = f"fastqc -o {qc_dir} -t {self.config.threads} {r1_file}"
        if r2_file:
            fastqc_cmd += f" {r2_file}"

        result = self.conda_runner.run(fastqc_cmd)

        fastp_cmd = f"fastp -i {r1_file} "
        if r2_file:
            fastp_cmd += f"-I {r2_file} "

        fastp_r1 = os.path.join(fastp_dir, f"{sample.sample_name}_R1.fastq.gz")
        fastp_r2 = os.path.join(fastp_dir, f"{sample.sample_name}_R2.fastq.gz")

        fastp_cmd += f"-o {fastp_r1} "
        if r2_file:
            fastp_cmd += f"-O {fastp_r2} "

        if self.config.adapter_trimming:
            fastp_cmd += "--detect_adapter_for_pe "

        fastp_cmd += f"--cut_front --cut_tail "
        fastp_cmd += f"--cut_mean_quality {self.config.quality_threshold} "
        fastp_cmd += f"--length_required {self.config.min_length} "
        fastp_cmd += f"--json {fastp_dir}/fastp.json --html {fastp_dir}/fastp.html "

        if r2_file:
            fastp_cmd += "--in2 {fastp_dir}/in2.fastq.gz --out2 {fastp_dir}/out2.fastq.gz "

        fastp_result = self.conda_runner.run(fastp_cmd)

        sample.qc_status = "completed"
        sample.output_files["fastp_r1"] = fastp_r1
        sample.output_files["fastp_r2"] = fastp_r2

        qc_stats = {
            "fastqc_passed": result.returncode == 0,
            "fastp_passed": fastp_result.returncode == 0,
            "qc_dir": qc_dir,
            "fastp_dir": fastp_dir
        }

        return result.returncode == 0, qc_stats

    def build_genome_index(self) -> tuple[bool, str]:
        if not self.config.reference_fasta:
            return False, "未提供参考基因组"

        index_dir = os.path.join(self.config.output_dir, "star_index")
        os.makedirs(index_dir, exist_ok=True)

        build_cmd = (
            f"STAR --runMode genomeGenerate "
            f"--runThreadN {self.config.threads} "
            f"--genomeDir {index_dir} "
            f"--genomeFastaFiles {self.config.reference_fasta} "
        )

        if self.config.annotation_gtf:
            build_cmd += f"--sjdbGTFfile {self.config.annotation_gtf} --sjdbOverhang 99"

        result = self.conda_runner.run(build_cmd, cwd=index_dir)

        if result.returncode == 0:
            self.config.genome_index_dir = index_dir
            return True, index_dir

        return False, result.stderr

    def run_alignment_for_sample(self, sample: SampleResult) -> tuple[bool, Dict]:
        if not self.config.genome_index_dir:
            return False, {"error": "基因组索引未构建"}

        sample_dir = sample.output_files["sample_dir"]
        fastp_dir = os.path.join(self.config.output_dir, "fastp", sample.sample_name)

        fastp_r1 = sample.output_files.get("fastp_r1")
        if not fastp_r1 or not os.path.exists(fastp_r1):
            fastp_r1 = sample.input_files[0]

        fastp_r2 = sample.output_files.get("fastp_r2")
        if fastp_r2 and os.path.exists(fastp_r2):
            read_files = f"{fastp_r1} {fastp_r2}"
            read_files_cmd = f"cat {fastp_r1} {fastp_r2} | zcat"
        else:
            read_files = fastp_r1
            read_files_cmd = f"zcat {fastp_r1}"

        star_cmd = (
            f"STAR --runMode alignReads "
            f"--runThreadN {self.config.threads} "
            f"--genomeDir {self.config.genome_index_dir} "
            f"--readFilesIn {sample.input_files[0]}"
        )

        if len(sample.input_files) > 1:
            star_cmd = (
                f"STAR --runMode alignReads "
                f"--runThreadN {self.config.threads} "
                f"--genomeDir {self.config.genome_index_dir} "
                f"--readFilesIn {sample.input_files[0]} {sample.input_files[1]} "
                f"--readFilesCommand \"zcat\" "
            )

        star_cmd += (
            f"--outSAMtype BAM SortedByCoordinate "
            f"--outSAMunmapped Within "
            f"--quantMode GeneCounts "
            f"--outFileNamePrefix {sample_dir}/ "
            f"--twopassMode Basic "
            f"--outReadsUnmapped Fastx "
        )

        result = self.conda_runner.run(star_cmd, cwd=sample_dir)

        bam_file = os.path.join(sample_dir, "Aligned.sortedByCoord.out.bam")

        if os.path.exists(bam_file):
            self.conda_runner.run(f"samtools index {bam_file}", cwd=sample_dir)

        samtools_stats_file = os.path.join(sample_dir, "alignment_stats.txt")
        samtools_stats = self.conda_runner.run(
            f"samtools stats {bam_file} > {samtools_stats_file}",
            cwd=sample_dir
        )

        log_file = os.path.join(sample_dir, "Log.final.out")
        mapping_stats = self._parse_star_log(log_file)

        if samtools_stats.returncode == 0 and os.path.exists(samtools_stats_file):
            detailed_stats = self._parse_samtools_stats(samtools_stats_file)
            if mapping_stats and detailed_stats:
                mapping_stats.mapping_rate = detailed_stats.get("overall_map_rate", mapping_stats.mapping_rate)
                mapping_stats.avg_depth = detailed_stats.get("avg_depth", mapping_stats.avg_depth)

        sample.alignment_status = "completed" if result.returncode == 0 else "failed"
        sample.mapping_stats = mapping_stats
        sample.output_files["bam"] = bam_file
        sample.output_files["alignment_stats"] = samtools_stats_file

        alignment_info = {
            "bam_file": bam_file,
            "alignment_stats_file": samtools_stats_file,
            "mapping_stats": mapping_stats.__dict__ if mapping_stats else {},
            "log_file": log_file
        }

        return result.returncode == 0, alignment_info

    def run_quantification_for_sample(self, sample: SampleResult) -> tuple[bool, Dict]:
        if not self.config.annotation_gtf:
            return True, {"status": "skipped", "reason": "无注释文件"}

        bam_file = sample.output_files.get("bam_file")
        if not bam_file or not os.path.exists(bam_file):
            return False, {"error": "BAM文件不存在"}

        quant_dir = os.path.join(self.config.output_dir, "quantification", sample.sample_name)
        os.makedirs(quant_dir, exist_ok=True)

        counts_file = os.path.join(quant_dir, "counts.txt")

        fc_cmd = (
            f"featureCounts -T {self.config.threads} "
            f"-p "  # paired-end mode
            f"-t exon -g gene_id "
            f"-a {self.config.annotation_gtf} "
            f"-o {counts_file} {bam_file}"
        )

        result = self.conda_runner.run(fc_cmd, cwd=quant_dir)

        sample.quantification_status = "completed" if result.returncode == 0 else "failed"
        sample.output_files["counts"] = counts_file

        return result.returncode == 0, {"counts_file": counts_file}

    def _parse_star_log(self, log_file: str) -> Optional[MappingStats]:
        if not os.path.exists(log_file):
            return None

        stats = MappingStats()

        with open(log_file, 'r') as f:
            content = f.read()

        patterns = {
            "total_reads": r"Number of input reads \|\s*([\d,]+)",
            "uniquely_mapped": r"Uniquely mapped reads number \|\s*([\d,]+)",
            "multi_mapped": r"Number of reads mapped to multiple loci \|\s*([\d,]+)",
            "mapping_rate": r"Mapping efficiency \|\s*([\d.]+)%",
        }

        for key, pattern in patterns.items():
            match = re.search(pattern, content)
            if match:
                value = match.group(1).replace(",", "")
                if key == "mapping_rate":
                    setattr(stats, key, float(value))
                else:
                    setattr(stats, key, int(value))

        if stats.total_reads > 0 and stats.uniquely_mapped > 0:
            stats.uniquely_mapped_rate = (stats.uniquely_mapped / stats.total_reads) * 100
            stats.uniquely_mapped = stats.total_reads - stats.uniquely_mapped

        return stats

    def _parse_samtools_stats(self, stats_file: str) -> Optional[Dict]:
        stats = {}
        try:
            with open(stats_file, 'r') as f:
                for line in f:
                    if line.startswith("SN"):
                        parts = line.strip().split("\t")
                        if len(parts) >= 3:
                            key = parts[1].strip()
                            value = parts[2].strip()

                            if key == "raw total sequences:":
                                stats["total_reads"] = int(value)
                            elif key == "reads mapped:":
                                stats["reads_mapped"] = int(value)
                            elif key == "reads mapped and paired:":
                                stats["reads_mapped_paired"] = int(value)
                            elif key == "overall alignment rate:":
                                stats["overall_map_rate"] = float(value.replace("%", ""))
                            elif key == "average length:":
                                stats["avg_length"] = float(value)
                            elif key == "insert size average:":
                                stats["insert_size_avg"] = float(value)
        except Exception as e:
            print(f"解析samtools stats失败: {e}")
            return None
        return stats

    def run_multiqc(self) -> tuple[bool, str]:
        multiqc_dir = os.path.join(self.config.output_dir, "multiqc")

        cmd = f"multiqc -o {multiqc_dir} {self.config.output_dir}"

        result = self.conda_runner.run(cmd)

        report_file = os.path.join(multiqc_dir, "multiqc_report.html")

        return result.returncode == 0, report_file

    def generate_summary_report(self) -> Dict[str, Any]:
        summary = {
            "project": os.path.basename(self.config.output_dir),
            "created_at": datetime.now().isoformat(),
            "config": {
                "input_dir": self.config.input_dir,
                "output_dir": self.config.output_dir,
                "reference": self.config.reference_fasta or self.config.genome_index_dir,
                "annotation": self.config.annotation_gtf,
                "threads": self.config.threads
            },
            "samples": {},
            "project_stats": {}
        }

        total_reads = 0
        total_mapped = 0
        avg_mapping_rate = 0

        for sample_name, sample in self.samples.items():
            sample_summary = {
                "input_files": sample.input_files,
                "qc_status": sample.qc_status,
                "alignment_status": sample.alignment_status,
                "quantification_status": sample.quantification_status,
                "output_files": {k: v for k, v in sample.output_files.items() if os.path.exists(str(v))}
            }

            if sample.mapping_stats:
                ms = sample.mapping_stats
                sample_summary["mapping_stats"] = {
                    "total_reads": ms.total_reads,
                    "uniquely_mapped": ms.uniquely_mapped,
                    "multi_mapped": ms.multi_mapped,
                    "mapping_rate": ms.mapping_rate,
                    "uniquely_mapped_rate": ms.uniquely_mapped_rate
                }

                total_reads += ms.total_reads
                total_mapped += ms.uniquely_mapped
                avg_mapping_rate += ms.mapping_rate

            summary["samples"][sample_name] = sample_summary

        num_samples = len(self.samples)
        if num_samples > 0:
            summary["project_stats"] = {
                "total_samples": num_samples,
                "total_reads": total_reads,
                "total_mapped": total_mapped,
                "overall_mapping_rate": (total_mapped / total_reads * 100) if total_reads > 0 else 0,
                "avg_mapping_rate": avg_mapping_rate / num_samples if num_samples > 0 else 0
            }

        summary_file = os.path.join(self.config.output_dir, "summary_report.json")
        with open(summary_file, 'w') as f:
            json.dump(summary, f, indent=2, ensure_ascii=False)

        return summary

    def run_full_pipeline(self) -> Dict[str, Any]:
        valid, msg = self.validate_inputs()
        if not valid:
            return {"error": msg, "status": "validation_failed"}

        if not self.create_output_structure():
            return {"error": "无法创建输出目录", "status": "mkdir_failed"}

        env_status = self.check_environment()
        if not any(env_status.values()):
            return {"error": "STAR环境未正确配置", "status": "env_not_ready"}

        if not self.config.genome_index_dir and self.config.reference_fasta:
            success, index_dir = self.build_genome_index()
            if not success:
                return {"error": f"索引构建失败: {index_dir}", "status": "index_failed"}

        self.samples = self.detect_samples()

        results = {
            "status": "running",
            "samples": {},
            "config": {
                "input_dir": self.config.input_dir,
                "output_dir": self.config.output_dir,
                "reference": self.config.reference_fasta or self.config.genome_index_dir,
                "annotation": self.config.annotation_gtf,
                "threads": self.config.threads
            },
            "stats": {
                "total_samples": len(self.samples),
                "completed_samples": 0,
                "failed_samples": 0
            }
        }

        for sample_name, sample in self.samples.items():
            qc_ok, _ = self.run_qc_for_sample(sample)
            if not qc_ok:
                results["stats"]["failed_samples"] += 1
                continue

            align_ok, align_info = self.run_alignment_for_sample(sample)
            if not align_ok:
                results["stats"]["failed_samples"] += 1
                continue

            quant_ok, _ = self.run_quantification_for_sample(sample)

            results["samples"][sample_name] = {
                "status": "completed" if align_ok else "failed",
                "mapping_stats": align_info.get("mapping_stats", {})
            }

            if align_ok:
                results["stats"]["completed_samples"] += 1

        multiqc_ok, report_file = self.run_multiqc()
        results["multiqc_report"] = report_file if multiqc_ok else None

        summary = self.generate_summary_report()

        try:
            reports = create_analysis_reports(summary, self.config.output_dir)
            results["reports"] = reports
        except Exception as e:
            import traceback
            print(f"报告生成失败: {e}")
            traceback.print_exc()
            results["reports"] = {"error": str(e)}

        results["summary"] = summary
        results["status"] = "completed"

        return results


def create_star_task(
    input_dir: str,
    output_dir: str,
    reference_fasta: str = None,
    annotation_gtf: str = None,
    genome_index_dir: str = None,
    threads: int = 8
) -> Dict[str, Any]:
    config = STARConfig(
        input_dir=input_dir,
        output_dir=output_dir,
        reference_fasta=reference_fasta or "",
        annotation_gtf=annotation_gtf or "",
        genome_index_dir=genome_index_dir or "",
        threads=threads
    )

    pipeline = STARPipeline(config)
    return pipeline.run_full_pipeline()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="STAR RNA-seq Pipeline")
    parser.add_argument("--input-dir", required=True, help="FASTQ文件目录")
    parser.add_argument("--output-dir", required=True, help="输出目录")
    parser.add_argument("--genome", required=True, help="参考基因组FASTA文件")
    parser.add_argument("--gtf", default="", help="GTF注释文件")
    parser.add_argument("--index-dir", default="", help="已有索引目录")
    parser.add_argument("--threads", type=int, default=8, help="线程数")

    args = parser.parse_args()

    result = create_star_task(
        input_dir=args.input_dir,
        output_dir=args.output_dir,
        reference_fasta=args.genome,
        annotation_gtf=args.gtf,
        genome_index_dir=args.index_dir,
        threads=args.threads
    )

    print(json.dumps(result, indent=2))