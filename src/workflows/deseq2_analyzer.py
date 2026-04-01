import os
import subprocess
import json
import pandas as pd
import numpy as np
from typing import Dict, List, Optional, Any
from dataclasses import dataclass


@dataclass
class DESeq2Config:
    counts_file: str = ""
    sample_table: str = ""
    condition_column: str = "condition"
    control_group: str = ""
    treatment_group: str = ""
    output_dir: str = "results/deseq2"
    padj_threshold: float = 0.05
    log2fc_threshold: float = 1.0


class DESeq2Analyzer:
    def __init__(self, conda_env_path: str = "$HOME/miniconda3/envs/rna-seq"):
        self.conda_env_path = conda_env_path.replace("$HOME", os.path.expanduser("~"))
        self.env_path = conda_env_path.replace("$HOME", os.path.expanduser("~"))

    def _run_r_command(self, r_script: str) -> Dict[str, Any]:
        mamba_path = os.popen("which mamba").read().strip() or "mamba"
        cmd = f"source ~/.bashrc && mamba run -p {self.env_path} Rscript -e \"{r_script}\""
        result = os.system(cmd)
        return {"returncode": result}

    def check_deseq2_installed(self) -> bool:
        check_script = 'if (!require("DESeq2")) quit(status=1)'
        result = os.system(f"source ~/.bashrc && mamba run -p {self.env_path} Rscript -e \"{check_script}\"")
        return result == 0

    def run_deseq2_analysis(self, counts_file: str, sample_table: str, output_dir: str,
                           control_group: str = None, treatment_group: str = None) -> Dict[str, Any]:
        os.makedirs(output_dir, exist_ok=True)

        r_script = f'''
library(DESeq2)

counts <- read.table("{counts_file}", header=TRUE, row.names=1)
coldata <- read.table("{sample_table}", header=TRUE, row.names=1)

dds <- DESeqDataSetFromMatrix(countData = counts,
                              colData = coldata,
                              design = ~ condition)

dds <- DESeq(dds)
res <- results(dds, contrast=c("condition", "{treatment_group or 'treated'}", "{control_group or 'control'}"))

resOrdered <- res[order(res$padj),]
write.csv(as.data.frame(resOrdered), file="{output_dir}/deseq2_results.csv")

summary_res <- summary(res)
write.csv(summary_res, file="{output_dir}/deseq2_summary.csv")

pdf("{output_dir}/MA_plot.pdf")
plotMA(res)
dev.off()

pdf("{output_dir}/volcano_plot.pdf")
log2FC <- res$log2FoldChange
negLogPval <- -log10(res$pvalue)
plot(log2FC, negLogPval, xlab="log2 Fold Change", ylab="-log10 p-value")
dev.off()
'''
        result = self._run_r_command(r_script.replace('\n', ' '))

        return {
            "status": "completed" if result.get("returncode", -1) == 0 else "failed",
            "output_dir": output_dir,
            "results_file": f"{output_dir}/deseq2_results.csv",
            "summary_file": f"{output_dir}/deseq2_summary.csv",
            "ma_plot": f"{output_dir}/MA_plot.pdf",
            "volcano_plot": f"{output_dir}/volcano_plot.pdf"
        }

    def create_sample_table(self, sample_names: List[str], conditions: List[str],
                           output_file: str) -> str:
        df = pd.DataFrame({
            "sample": sample_names,
            "condition": conditions
        })
        df.to_csv(output_file, index=False)
        return output_file

    def parse_results(self, results_file: str, padj_threshold: float = 0.05,
                     log2fc_threshold: float = 1.0) -> Dict[str, Any]:
        if not os.path.exists(results_file):
            return {"error": "Results file not found"}

        df = pd.read_csv(results_file)

        df_significant = df[(df['padj'] < padj_threshold) &
                            (abs(df['log2FoldChange']) > log2fc_threshold)]

        up_genes = df_significant[df_significant['log2FoldChange'] > 0]
        down_genes = df_significant[df_significant['log2FoldChange'] < 0]

        return {
            "total_genes": len(df),
            "significant_genes": len(df_significant),
            "upregulated": len(up_genes),
            "downregulated": len(down_genes),
            "top_upregulated": up_genes.head(20)[["gene", "log2FoldChange", "padj"]].to_dict("records") if len(up_genes) > 0 else [],
            "top_downregulated": down_genes.head(20)[["gene", "log2FoldChange", "padj"]].to_dict("records") if len(down_genes) > 0 else []
        }


def run_deseq2(counts_file: str, sample_table: str, output_dir: str,
               control: str = None, treatment: str = None) -> Dict[str, Any]:
    analyzer = DESeq2Analyzer()
    return analyzer.run_deseq2_analysis(counts_file, sample_table, output_dir, control, treatment)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="DESeq2 Differential Expression Analysis")
    parser.add_argument("--counts", required=True, help="Path to counts file")
    parser.add_argument("--samples", required=True, help="Path to sample table")
    parser.add_argument("--control", help="Control group name")
    parser.add_argument("--treatment", help="Treatment group name")
    parser.add_argument("--output", default="results/deseq2", help="Output directory")

    args = parser.parse_args()

    result = run_deseq2(args.counts, args.samples, args.output, args.control, args.treatment)
    print(json.dumps(result, indent=2))