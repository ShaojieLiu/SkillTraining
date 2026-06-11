#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SkillTraining 生成脚本 - 通用版
================================

完全隔离的生成环境：只读取 SKILL.md + 输入样本，通过 LLM API 生成输出。
不接触评分标准、参照标准、历史分数 —— 防止 context 污染。

用法:
    python framework/generate.py
    python framework/generate.py --model gpt-4o --concurrency 3
    python framework/generate.py --file sample-001.md

环境变量:
    OPENAI_API_KEY 或 CUSTOM_API_KEY — LLM API key
"""

import argparse
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Dict, Optional

import yaml

try:
    import httpx
except ImportError:
    print("需要 httpx: pip install httpx")
    sys.exit(1)

ROOT = Path.cwd()
CONFIG_FILE = ROOT / "framework" / "config.yaml"

_CONFIG: Optional[Dict] = None


def load_config():
    global _CONFIG
    if _CONFIG is not None:
        return _CONFIG
    with open(CONFIG_FILE, encoding="utf-8") as f:
        _CONFIG = yaml.safe_load(f)
    return _CONFIG


def get_skill_dir() -> Path:
    cfg = load_config()
    return ROOT / cfg["project"]["skill_dir"]


def get_skill_file() -> Path:
    cfg = load_config()
    return get_skill_dir() / cfg["project"]["skill_file"]


def get_input_dir() -> Path:
    cfg = load_config()
    return ROOT / cfg["paths"]["input_dir"]


def get_output_dir() -> Path:
    cfg = load_config()
    return ROOT / cfg["paths"]["output_dir"]


def collect_skill_files() -> str:
    """读取技能目录下所有文件，拼成 system prompt"""
    skill_dir = get_skill_dir()
    parts = []
    for f in sorted(skill_dir.iterdir()):
        if f.is_file() and f.suffix in (".md", ".txt"):
            content = f.read_text(encoding="utf-8")
            if f.name == "SKILL.md":
                # SKILL.md 作为主指令，放在最前面
                parts.insert(0, content)
            else:
                parts.append(content)
    return "\n\n---\n\n".join(parts)


def generate_one(client, model: str, max_tokens: int, temperature: float,
                 skill_content: str, input_file: Path, output_file: Path):
    """为一份输入生成输出，带重试"""
    transcript = input_file.read_text(encoding="utf-8")

    messages = [
        {"role": "system", "content": skill_content},
        {
            "role": "user",
            "content": "请根据以上系统指令，为下面的内容生成输出。\n\n---\n\n" + transcript,
        },
    ]

    for attempt in range(5):
        try:
            resp = client.post(
                "/v1/chat/completions",
                json={
                    "model": model,
                    "messages": messages,
                    "max_tokens": max_tokens,
                    "temperature": temperature,
                },
                timeout=300,
            )
            resp.raise_for_status()
            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            output_file.write_text(content, encoding="utf-8")
            print(f"  OK  {input_file.name}")
            return
        except httpx.HTTPStatusError as e:
            if e.response.status_code in (429, 503, 502, 500):
                wait = 30 * (attempt + 1)
                print(f"  {e.response.status_code} 错误，等待 {wait}s... ({input_file.name})")
                time.sleep(wait)
            else:
                raise
        except Exception as e:
            wait = 10 * (attempt + 1)
            print(f"  错误: {e}, 等待 {wait}s 重试...")
            time.sleep(wait)

    print(f"  FAIL {input_file.name}")
    sys.exit(1)


def main():
    cfg = load_config()
    gen_cfg = cfg["generation"]

    parser = argparse.ArgumentParser(description="SkillTraining 生成脚本（隔离环境）")
    parser.add_argument("--model", default=gen_cfg.get("model", "gpt-4o"))
    parser.add_argument("--base-url", default=gen_cfg.get("base_url", "https://api.openai.com/v1"))
    parser.add_argument("--api-key", default=(
        os.environ.get("CUSTOM_API_KEY") or
        os.environ.get("OPENAI_API_KEY", "")
    ))
    parser.add_argument("--max-tokens", type=int, default=gen_cfg.get("max_tokens", 8192))
    parser.add_argument("--temperature", type=float, default=gen_cfg.get("temperature", 0.0))
    parser.add_argument("--concurrency", type=int, default=gen_cfg.get("concurrency", 1))
    parser.add_argument("--file", help="只生成指定文件（文件名，不含路径）")
    args = parser.parse_args()

    # 收集技能内容
    skill_content = collect_skill_files()
    if not skill_content.strip():
        print("错误: 技能目录为空，请至少创建 src/<skill-name>/SKILL.md")
        sys.exit(1)

    # 输入文件
    input_dir = get_input_dir()
    input_files = sorted(input_dir.glob("*.md"))

    if args.file:
        input_files = [f for f in input_files if f.name == args.file]
        if not input_files:
            print(f"文件未找到: {args.file}")
            sys.exit(1)

    if not input_files:
        print(f"错误: {input_dir} 中没有 .md 文件")
        sys.exit(1)

    # 输出目录
    output_dir = get_output_dir()
    output_dir.mkdir(parents=True, exist_ok=True)
    if not args.file:
        for f in output_dir.glob("*"):
            f.unlink()

    print(f"开始生成: {len(input_files)} 份样本, 模型={args.model}, 并发={args.concurrency}")

    def _gen(input_file):
        client = httpx.Client(
            base_url=args.base_url,
            headers={"Authorization": f"Bearer {args.api_key}"},
            timeout=httpx.Timeout(300),
        )
        try:
            out = output_dir / input_file.name
            generate_one(
                client, args.model, args.max_tokens, args.temperature,
                skill_content, input_file, out,
            )
        finally:
            client.close()

    if args.concurrency == 1:
        for f in input_files:
            _gen(f)
            time.sleep(1)
    else:
        with ThreadPoolExecutor(max_workers=args.concurrency) as executor:
            futures = {executor.submit(_gen, f): f for f in input_files}
            for future in as_completed(futures):
                try:
                    future.result()
                except SystemExit:
                    print(f"  FAIL (worker exited)")
                except Exception as e:
                    print(f"  FAIL {futures[future].name}: {e}")

    print(f"\n完成! 输出目录: {output_dir}")


if __name__ == "__main__":
    main()