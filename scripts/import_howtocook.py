"""HowToCook 菜谱导入脚本。

作用：
    扫描本地 HowToCook 仓库中的 Markdown 菜谱，解析菜名、食材和步骤，
    合并写入 data/recipes.json。

关联模块：
    scripts/tag_recipes.py 会继续为导入后的 recipes.json 生成标签。
    agent.py 最终读取 data/recipes.json 或 data/recipes_tagged.json。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import resolve_project_path


def load_existing_recipes(path: Path) -> List[dict]:
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def save_recipes(path: Path, recipes: List[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(recipes, ensure_ascii=False, indent=2), encoding="utf-8")


def normalize_name(name: str) -> str:
    return re.sub(r"\s+", " ", name.strip())


def dedup_by_name(recipes: List[dict]) -> List[dict]:
    seen = set()
    out = []
    for r in recipes:
        n = normalize_name(r.get("name", ""))
        if not n or n in seen:
            continue
        seen.add(n)
        out.append(r)
    return out


def parse_ingredients_block(lines: List[str]) -> Dict[str, str]:
    """
    尽力解析：
    - 支持 "- 鸡蛋 2 个" / "- 鸡蛋：2个" / "鸡蛋 2个"
    - 解析不出来的行会被忽略
    """
    ingredients: Dict[str, str] = {}

    for raw in lines:
        s = raw.strip().lstrip("-").strip()
        if not s:
            continue

        # 形式1：食材：用量
        if "：" in s:
            a, b = s.split("：", 1)
            a, b = a.strip(), b.strip()
            if a:
                ingredients[a] = b or "适量/按需"
            continue

        # 形式2：食材 用量（用空格分割）
        parts = re.split(r"\s+", s, maxsplit=1)
        if len(parts) == 2:
            name, qty = parts[0].strip(), parts[1].strip()
            if name:
                ingredients[name] = qty or "适量/按需"
            continue

        # 形式3：只有食材名
        if s:
            ingredients[s] = "适量/按需"

    return ingredients


def parse_steps_block(lines: List[str]) -> List[str]:
    steps = []
    for raw in lines:
        s = raw.strip()
        s = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", s).strip()
        if not s:
            continue
        if s.startswith("```"):
            continue
        numbered = re.match(r"^\d+[\.、]\s*(.+)$", s)
        if numbered:
            steps.append(numbered.group(1))
        elif s.startswith(("- ", "* ")):
            detail = s[2:].strip()
            if raw[:1].isspace() and steps:
                steps[-1] += "；" + detail
            else:
                steps.append(detail)
        elif steps and raw[:1].isspace():
            steps[-1] += "；" + s
    return steps


def split_sections(md_text: str) -> Dict[str, List[str]]:
    """
    非严格 Markdown 解析：按二级标题/常见关键字切分
    """
    lines = md_text.splitlines()

    sections: Dict[str, List[str]] = {}
    current = "body"
    sections[current] = []

    header_re = re.compile(r"^\s{0,3}#{1,6}\s*(.+?)\s*$")
    for line in lines:
        m = header_re.match(line)
        if m:
            title = m.group(1).strip().lower()
            # 常见标题归一化
            if "食材" in title or "材料" in title or "原料" in title:
                current = "ingredients"
            elif "步骤" in title or "做法" in title or "制作" in title:
                current = "steps"
            elif title == "计算":
                current = "quantities"
            elif title == "操作":
                current = "steps"
            else:
                current = f"h:{title}"
            sections.setdefault(current, [])
        else:
            sections.setdefault(current, []).append(line)

    return sections


def guess_title(md_text: str, fallback: str) -> str:
    # 优先取第一个 Markdown 标题
    for line in md_text.splitlines():
        m = re.match(r"^\s*#\s+(.+?)\s*$", line)
        if m:
            return normalize_name(m.group(1))
    # 否则用文件名
    return normalize_name(fallback)


def explicit_servings(md_text: str) -> int | None:
    """仅接受独立份量声明；范围或互相冲突的声明不猜测。"""
    declaration = re.compile(r"^\s*(?:[-*]\s*)?(?:基准份量|食用人数|适合人数|份数|供餐人数)\s*[:：]\s*(.*?)\s*$")
    sentence = re.compile(r"^\s*(?:[-*]\s*)?一份(?:约可供|可供|正好够|正好够|够|适合)\s*(.*?)\s*(?:个人|人)(?:食用|吃)?[。.!！]?\s*$")
    values = set()
    for line in md_text.splitlines():
        match = declaration.fullmatch(line)
        if not match:
            match = sentence.fullmatch(line)
        if not match:
            continue
        number = re.fullmatch(r"(\d{1,2})(?:\s*(?:人份|人|份))?" if match.re is sentence
                              else r"(\d{1,2})\s*(?:人份|人|份)", match.group(1))
        if not number:
            return None
        values.add(int(number.group(1)))
    if len(values) != 1:
        return None
    value = values.pop()
    return value if 1 <= value <= 20 else None


def explicit_batch_ingredients(md_text: str) -> dict[str, str]:
    """提取计算段明确的一批用量；不把总量、倍数或可选项当成固定用量。"""
    if explicit_servings(md_text) is None:
        return {}
    lines = split_sections(md_text).get("quantities", [])
    if any("总量" in line or "*份数" in line or "* 份数" in line for line in lines):
        return {}
    if not any(line.strip() in ("每份：", "每份:") for line in lines):
        return {}
    started = False
    in_list = False
    result = {}
    pattern = re.compile(r"^[-*]\s*([^\s：:（）()]+)\s*(?:[:：]\s*|\s+)(\d+(?:\.\d+)?)\s*(kg|g|ml|克|公斤|斤|个|片|颗|瓣|只|块|小块)(?:\s*[（(][^）)]*[）)])?\s*$", re.I)
    for line in lines:
        s = line.strip()
        if s in ("每份：", "每份:"):
            started = True
            continue
        if not s:
            continue
        if not started:
            continue
        if not s.startswith(("- ", "* ")):
            if in_list:
                break
            continue
        in_list = True
        if "可选" in s or "或" in s or "*" in s:
            return {}
        match = pattern.fullmatch(s)
        if not match:
            return {}
        name, amount, unit = match.groups()
        if name in result:
            return {}
        result[name] = amount + unit
        started = True
    return result if started else {}


def merge_complete_batch(original, quantities):
    """保留原食材名称，拒绝遗漏或歧义匹配的批次。"""
    def key(name):
        return re.sub(r"\s*[（(][^）)]*[）)]\s*$", "", name).strip()

    indexed = {}
    for name, amount in quantities.items():
        normalized = key(name)
        if normalized in indexed:
            return None
        indexed[normalized] = amount
    names = [key(name) for name in original]
    if len(set(names)) != len(names) or set(names) != set(indexed):
        return None
    return {name: indexed[key(name)] for name in original}


def merge_partial_batch(original, quantities):
    """只更新唯一匹配项，未解析食材保持原来的未知用量。"""
    def key(name):
        return re.sub(r"\s*[（(][^）)]*[）)]\s*$", "", name).strip()

    names = [key(name) for name in original]
    values = [key(name) for name in quantities]
    if len(set(names)) != len(names) or len(set(values)) != len(values):
        return None
    indexed = {key(name): amount for name, amount in quantities.items()}
    if not set(indexed).issubset(names):
        return None
    return {name: indexed.get(key(name), amount) for name, amount in original.items()}


def explicit_complete_batch(md_text: str) -> tuple[int, dict[str, str]] | None:
    """仅接受计算段全部行均为确定用量的固定人数批次。"""
    # 步骤出现额外的范围用量时，计算段可能并不完整。
    steps = "\n".join(split_sections(md_text).get("steps", []))
    if re.search(r"\d+(?:\.\d+)?\s*(?:kg|g|ml|克|公斤|斤|个|片|颗|瓣|只|根)?\s*[-~～至]\s*\d+(?:\.\d+)?\s*(?:kg|g|ml|克|公斤|斤|个|片|颗|瓣|只|根)", steps, re.I):
        return None
    lines = [line.strip() for line in split_sections(md_text).get("quantities", []) if line.strip()]
    if len(lines) < 2:
        return None
    declaration = re.fullmatch(
        r"(?:(?:一份正好够|一份约可供|一份可供)\s*)?(\d{1,2})\s*人(?:食用|吃)?(?:的版本|版本)?[。.!！]?",
        lines[0],
    )
    if not declaration or not 1 <= int(declaration.group(1)) <= 20:
        return None
    pattern = re.compile(
        r"[-*]\s*([^\s：:（）()、，,]+)\s*(?:[:：]\s*|\s+)"
        r"(\d+(?:\.\d+)?)\s*(kg|g|ml|克|公斤|斤|个|片|颗|瓣|只|根)"
        r"(?:\s*[（(]约\s*\d+(?:\.\d+)?\s*(?:g|克|kg)\s*[）)])?\s*", re.I
    )
    ingredients = {}
    for line in lines[1:]:
        match = pattern.fullmatch(line)
        if not match or any(word in line[1:] for word in ("或", "可选", "*")):
            return None
        name, amount, unit = match.groups()
        if name in ingredients or float(amount) <= 0:
            return None
        ingredients[name] = amount + unit
    return int(declaration.group(1)), ingredients


def explicit_single_serving_batch(md_text: str) -> tuple[int, dict[str, str]] | None:
    """解析计算段中独立的固定人数和完整简单用量；遇到复杂表达即放弃。"""
    lines = [line.strip() for line in split_sections(md_text).get("quantities", []) if line.strip()]
    if len(lines) < 2:
        return None
    declaration = re.fullmatch(
        r"(?:(?:一份正好够|一份约可供|一份可供)\s*)?(\d{1,2})\s*人(?:食用|吃)?(?:的版本|版本)?[。.!！]?",
        lines[0],
    )
    if not declaration or not 1 <= int(declaration.group(1)) <= 20:
        return None
    ingredients = {}
    pattern = re.compile(
        r"[-*]\s*([^\s：:（）()、，,]+)\s*(?:[:：]\s*|\s+)"
        r"(\d+(?:\.\d+)?)\s*(kg|g|ml|克|公斤|斤|个|片|颗|瓣|只|根)"
        r"(?:\s*[（(]约\s*\d+(?:\.\d+)?\s*(?:g|克|kg)[）)])?\s*", re.I
    )
    for line in lines[1:]:
        match = pattern.fullmatch(line)
        if not match:
            # 不解释复杂用量；调用方保留原始未知项。
            continue
        name, amount, unit = match.groups()
        if name in ingredients or float(amount) <= 0:
            return None
        ingredients[name] = amount + unit
    return (int(declaration.group(1)), ingredients) if ingredients else None


def parse_recipe_md(md_path: Path) -> Tuple[dict | None, str | None]:
    """
    返回：(recipe_dict 或 None, error_message 或 None)
    """
    try:
        text = md_path.read_text(encoding="utf-8")
    except Exception as e:
        return None, f"read_error: {e}"

    title = guess_title(text, md_path.stem)

    sections = split_sections(text)

    ing_lines = sections.get("ingredients", [])
    # Calculation sections often contain the actual per-batch quantities.
    quantity_lines = sections.get("quantities", [])
    per_batch = []
    in_batch = False
    for line in quantity_lines:
        if line.strip() in ("每份：", "每份:"):
            in_batch = True
        elif in_batch and line.strip().startswith(("- ", "* ")):
            per_batch.append(line)
        elif in_batch and line.strip():
            break
    if per_batch and explicit_servings(text):
        ing_lines = per_batch
    step_lines = sections.get("steps", [])

    ingredients = parse_ingredients_block(ing_lines)
    steps = parse_steps_block(step_lines)

    # 兜底：如果没有明确 ingredients/steps 标题，尝试从 body 中猜
    if not ingredients:
        body = sections.get("body", [])
        # 找类似“食材/材料”关键字后面的若干行
        for i, line in enumerate(body):
            if any(k in line for k in ["食材", "材料", "原料"]):
                ingredients = parse_ingredients_block(body[i + 1 : i + 30])
                break

    if not steps:
        body = sections.get("body", [])
        for i, line in enumerate(body):
            if any(k in line for k in ["步骤", "做法", "制作"]):
                steps = parse_steps_block(body[i + 1 : i + 80])
                break

    if not ingredients or not steps:
        return None, "missing_ingredients_or_steps"

    recipe = {
        "name": title,
        "ingredients": ingredients,
        "steps": steps,
    }
    servings = explicit_servings(text)
    if servings is not None:
        recipe["base_servings"] = servings
        recipe["base_servings_source"] = "source_explicit"
        quantities = explicit_batch_ingredients(text)
        if quantities:
            recipe["ingredients"] = quantities
    else:
        batch = explicit_complete_batch(text)
        if batch:
            merged = merge_complete_batch(ingredients, batch[1])
            if merged:
                recipe["base_servings"], recipe["ingredients"] = batch[0], merged
                recipe["base_servings_source"] = "source_explicit"
    return recipe, None


def find_md_files(repo_dir: Path) -> List[Path]:
    # HowToCook 常见目录是 dishes/，但我们做宽松扫描：找 repo 下所有 .md（排除 README、docs）
    md_files = []
    for p in repo_dir.rglob("*.md"):
        rel = str(p.relative_to(repo_dir)).lower()
        if rel.endswith("readme.md"):
            continue
        if any(rel.startswith(prefix) for prefix in ["docs/", ".github/", "site/", "build/"]):
            continue
        md_files.append(p)
    return md_files


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--howtocook-repo", required=True, help="HowToCook 仓库本地路径（你 git clone 下来的目录）")
    ap.add_argument("--out", default=str(ROOT / "data" / "recipes.json"), help="输出到你的项目 recipes.json 路径")
    ap.add_argument("--max", type=int, default=0, help="最多导入多少条（0=不限制）")
    args = ap.parse_args()

    repo_dir = resolve_project_path(args.howtocook_repo)
    out_path = resolve_project_path(args.out)

    existing = load_existing_recipes(out_path)
    existing_names = {normalize_name(r.get("name", "")) for r in existing if isinstance(r, dict)}

    md_files = find_md_files(repo_dir)

    imported: List[dict] = []
    skipped: List[Tuple[str, str]] = []

    for md in md_files:
        recipe, err = parse_recipe_md(md)
        if recipe is None:
            skipped.append((str(md), err or "unknown"))
            continue

        n = normalize_name(recipe["name"])
        if n in existing_names:
            continue

        imported.append(recipe)
        existing_names.add(n)

        if args.max and len(imported) >= args.max:
            break

    merged = dedup_by_name(existing + imported)
    save_recipes(out_path, merged)

    print(f"[OK] scanned_md_files={len(md_files)} imported={len(imported)} merged_total={len(merged)} out={out_path}")
    if skipped:
        print(f"[WARN] skipped={len(skipped)} (showing first 30)")
        for p, reason in skipped[:30]:
            print(f"  - {p} :: {reason}")


if __name__ == "__main__":
    main()
