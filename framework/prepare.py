#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SkillTraining 迭代基础设施 - 通用版
=====================================

机械化操作，不包含任何业务逻辑：
- 版本号自增管理
- Git commit 自动化
- results.tsv 写入
- keep/discard 判定 + 清理/回滚

用法:
    # 开始新一轮迭代
    python framework/prepare.py start --change-summary "增加穷举规则"

    # 记录评分结果（自动判定 keep/discard）
    python framework/prepare.py record \
        --dim accuracy=4.2 --dim completeness=3.8 --dim clarity=4.0 \
        --dim hallucination=4.5 --dim conciseness=4.5 --dim formatting=4.0 \
        --dim reference_similarity=3.5 \
        --change-summary "N份样本，model-A生成，model-B评分；本轮改动描述"

    # 基线模式
    python framework/prepare.py record --baseline \
        --dim accuracy=4.0 --dim completeness=3.5 ... \
        --change-summary "新基线：N份样本，model-A生成，model-B评分"
"""

import argparse
import csv
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path
from typing import Dict, List, Optional

import yaml

ROOT = Path.cwd()
FRAMEWORK = ROOT / "framework"
CONFIG_FILE = FRAMEWORK / "config.yaml"

# 缓存配置
_CONFIG: Optional[Dict] = None


def load_config() -> Dict:
    """加载 config.yaml，缓存"""
    global _CONFIG
    if _CONFIG is not None:
        return _CONFIG
    if not CONFIG_FILE.exists():
        print("错误: 未找到 framework/config.yaml，请在项目根目录放置配置文件")
        sys.exit(1)
    with open(CONFIG_FILE, encoding="utf-8") as f:
        _CONFIG = yaml.safe_load(f)
    return _CONFIG


def get_dimensions() -> List[Dict]:
    """获取评分维度列表"""
    cfg = load_config()
    return cfg["evaluation"]["dimensions"]


def get_dim_names() -> List[str]:
    """获取所有维度名（snake_case）"""
    return [d["name"] for d in get_dimensions()]


def get_weight(dim_name: str) -> float:
    """获取指定维度的权重"""
    for d in get_dimensions():
        if d["name"] == dim_name:
            return d["weight"]
    return 0.0


def get_project_name() -> str:
    cfg = load_config()
    return cfg["project"]["name"]


def get_skill_dir() -> Path:
    cfg = load_config()
    return ROOT / cfg["project"]["skill_dir"]


def get_output_dir() -> Path:
    cfg = load_config()
    return ROOT / cfg["paths"]["output_dir"]


def get_input_dir() -> Path:
    cfg = load_config()
    return ROOT / cfg["paths"]["input_dir"]


def get_scores_file() -> Path:
    cfg = load_config()
    return ROOT / cfg["paths"]["scores_file"]


def get_results_tsv() -> Path:
    return FRAMEWORK / "results.tsv"


# --- 版本号 ---

def get_next_version() -> str:
    results = get_results_tsv()
    if not results.exists() or results.stat().st_size == 0:
        return "v001"
    with open(results) as f:
        reader = csv.DictReader(f, delimiter="\t")
        rows = list(reader)
    if not rows:
        return "v001"
    last_version = rows[-1]["version"]
    num = int(last_version[1:]) + 1
    return f"v{num:03d}"


def get_last_keep_score() -> Optional[float]:
    """获取最后一个 keep/baseline 状态的总分"""
    results = get_results_tsv()
    if not results.exists():
        return None
    with open(results) as f:
        reader = csv.DictReader(f, delimiter="\t")
        rows = list(reader)
    for row in reversed(rows):
        if row["status"] in ("keep", "baseline"):
            return float(row["total_score"])
    return None


# --- 总分计算 ---

def calculate_total(scores: Dict[str, float]) -> float:
    """按 config.yaml 公式计算总分"""
    cfg = load_config()
    formula = cfg["evaluation"]["total_formula"]
    ref_dim = formula.get("reference_dimension", "")

    # 维度加权分
    dim_weighted = 0.0
    dim_total_weight = 0.0
    for d in get_dimensions():
        name = d["name"]
        if name != ref_dim and name in scores:
            dim_weighted += scores[name] * d["weight"]
            dim_total_weight += d["weight"]

    # 如果有参照维度且配置了权重，纳入计算
    ref_score = scores.get(ref_dim, 0.0) if ref_dim else 0.0
    total = dim_weighted * formula["dimension_weight"] + ref_score * formula["reference_similarity_weight"]
    return round(total, 2)


# --- 清理 / 回滚 ---

def clean_output():
    """清空输出目录和评分细节表"""
    output_dir = get_output_dir()
    if output_dir.exists():
        for f in output_dir.iterdir():
            if f.is_file():
                f.unlink()
            elif f.is_dir():
                shutil.rmtree(f)

    scores_file = get_scores_file()
    if scores_file.exists():
        scores_file.unlink()


def rollback_skill():
    """回滚技能目录到上一次 commit 的状态"""
    skill_dir = get_skill_dir()
    skill_rel = skill_dir.relative_to(ROOT)
    subprocess.run(
        ["git", "checkout", "HEAD~1", "--", str(skill_rel) + "/"],
        cwd=ROOT, check=True,
    )


def update_skill_version(version: str):
    """同步 SKILL.md 的 version 字段"""
    skill_dir = get_skill_dir()
    cfg = load_config()
    skill_file = skill_dir / cfg["project"]["skill_file"]
    if not skill_file.exists():
        return

    num = int(version[1:])
    new_ver = f'version: "0.1.{num:03d}"'

    content = skill_file.read_text(encoding="utf-8")
    updated = re.sub(r'version:\s*"[^"]*"', new_ver, content, count=1)
    skill_file.write_text(updated, encoding="utf-8")


# --- 命令 ---

def cmd_start(args):
    """开始新一轮迭代"""
    version = get_next_version()
    last_score = get_last_keep_score()
    output_dir = get_output_dir()
    input_dir = get_input_dir()

    output_dir.mkdir(parents=True, exist_ok=True)
    clean_output()

    # 同步 SKILL.md 版本号
    update_skill_version(version)

    input_files = sorted(input_dir.glob("*.md"))
    if not input_files:
        print("错误: input_dir 中没有 .md 文件")
        print(f"  请将输入样本放入: {input_dir}")
        sys.exit(1)

    print("=" * 60)
    print(f"  新一轮迭代: {version}")
    print(f"  上轮最佳得分: {last_score or 'N/A (首轮)'}")
    print(f"  变更说明: {args.change_summary}")
    print("=" * 60)
    print(f"  ✓ 已清空: {output_dir}")
    print(f"  待生成: {len(input_files)} 份样本")
    print("=" * 60)
    print()
    print("  agent 现在应该：")
    print("  1. 对每份输入样本，用 SKILL.md 生成输出")
    print(f"  2. 存入 {output_dir}（文件名与输入相同）")
    print("  3. 对每份输出执行评分")
    print("  4. 调用: python framework/prepare.py record ...")


def cmd_record(args):
    """记录评分结果，判定 keep/discard，执行清理/回滚"""
    dim_names = get_dim_names()

    # 解析 --dim key=value
    scores: Dict[str, float] = {}
    if hasattr(args, 'dim') and args.dim:
        for item in args.dim:
            parts = item.split("=", 1)
            if len(parts) == 2:
                scores[parts[0]] = float(parts[1])
            else:
                print(f"警告: 忽略无效参数 --dim {item}（应该是 key=value）")

    # 验证所有维度都已提供
    for name in dim_names:
        if name not in scores:
            print(f"错误: 缺少维度 '{name}'，请通过 --dim {name}=X.X 提供")
            sys.exit(1)

    total = calculate_total(scores)
    last_score = get_last_keep_score()
    version = get_next_version()

    # 判定 status
    if last_score is None or args.baseline:
        status = "baseline"
    elif total >= last_score:
        status = "keep"
    else:
        status = "discard"

    # 构建 results.tsv 行
    row = {
        "version": version,
        "date": date.today().isoformat(),
    }
    for name in dim_names:
        row[name] = format(scores[name], ".2f")
    row["total_score"] = format(total, ".2f")
    row["status"] = status
    row["change_summary"] = args.change_summary

    # 写入 results.tsv
    results_file = get_results_tsv()
    file_exists = results_file.exists() and results_file.stat().st_size > 0
    fieldnames = list(row.keys())

    with open(results_file, "a") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter="\t")
        if not file_exists:
            writer.writeheader()
        writer.writerow(row)

    # Git commit
    project_name = get_project_name()
    subprocess.run(["git", "add", "-A"], cwd=ROOT, check=True)

    if status == "baseline":
        msg = f"baseline {version}: {args.change_summary} [{status}, score={total}]"
    else:
        msg = f"exp {version}: {args.change_summary} [{status}, score={total}]"
    subprocess.run(["git", "commit", "-m", msg, "--allow-empty"], cwd=ROOT, check=True)

    print()
    print("=" * 60)
    print(f"  结果: {version}")
    print(f"  总分: {total} (上轮最佳: {last_score or 'N/A'})")
    print(f"  status: {status}")
    print("=" * 60)

    # 执行清理/回滚
    if status in ("keep", "baseline"):
        clean_output()
        subprocess.run(["git", "add", "-A"], cwd=ROOT, check=True)
        subprocess.run(
            ["git", "commit", "-m", f"cleanup {version}: 清理生成输出", "--allow-empty"],
            cwd=ROOT, check=True,
        )
        print(f"  ✓ 已清理生成输出")
    else:
        clean_output()
        rollback_skill()
        subprocess.run(["git", "add", "-A"], cwd=ROOT, check=True)
        subprocess.run(
            ["git", "commit", "-m", f"discard {version}: 清理输出 + 回滚 skill"],
            cwd=ROOT, check=True,
        )
        print(f"  ✓ 已清理生成输出")
        print(f"  ✓ 已回滚 skill 到上一版本")
    print("=" * 60)


def main():
    parser = argparse.ArgumentParser(
        description=f"SkillTraining 迭代基础设施",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python framework/prepare.py start --change-summary "增加逐段扫描规则"
  python framework/prepare.py record \\
      --dim accuracy=4.2 --dim completeness=3.8 --dim clarity=4.0 \\
      --dim hallucination=4.5 --dim conciseness=4.5 --dim formatting=4.0 \\
      --dim reference_similarity=3.5 \\
      --change-summary "5份样本，gpt-4o生成，claude评分；增加逐段扫描"
  python framework/prepare.py record --baseline \\
      --dim accuracy=4.0 ... \\
      --change-summary "新基线：10份样本"
"""
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # start
    p_start = sub.add_parser("start", help="开始新一轮迭代")
    p_start.add_argument("--change-summary", required=True, help="本轮改动描述")

    # record
    p_record = sub.add_parser("record", help="记录评分结果")
    p_record.add_argument("--dim", action="append", metavar="NAME=VALUE",
                           help="维度分数（可重复，如 --dim accuracy=4.2）")
    p_record.add_argument("--change-summary", required=True, help="本轮改动描述")
    p_record.add_argument("--baseline", action="store_true",
                           help="基线模式，始终 keep")

    args = parser.parse_args()

    if args.command == "start":
        cmd_start(args)
    elif args.command == "record":
        cmd_record(args)


if __name__ == "__main__":
    main()
