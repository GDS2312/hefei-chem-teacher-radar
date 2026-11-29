"""考生画像匹配、专业代码排雷、舒适度星级、红黄蓝灯分级与白话摘要引擎。"""
from __future__ import annotations

import hashlib
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Tuple

import yaml

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
PROFILE_PATH = ROOT_DIR / "config" / "profile.yaml"


def load_profile() -> Dict[str, Any]:
    with open(PROFILE_PATH, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def make_dedup_key(title: str, source_tier: str = "") -> str:
    norm = re.sub(r"[\s\-—_·【】\[\]()（）《》:：,，.。!！?？]+", "", title.lower())
    h = hashlib.sha1(norm.encode("utf-8")).hexdigest()[:16]
    return f"item:{h}"


def detect_region(title: str, body: str = "", default_region: str = "合肥全市") -> str:
    regions = [
        ("肥西县", ["肥西", "铭传高中"]),
        ("肥东县", ["肥东"]),
        ("巢湖市", ["巢湖"]),
        ("长丰县", ["长丰"]),
        ("庐江县", ["庐江"]),
        ("市直", ["市直", "合肥一中", "合肥二中", "合肥三中", "合肥四中", "合肥五中", "合肥六中", "合肥七中", "合肥八中", "合肥九中", "合肥十中", "一六八", "实验高级中学"]),
        ("包河区", ["包河"]),
        ("蜀山区", ["蜀山"]),
        ("庐阳区", ["庐阳"]),
        ("瑶海区", ["瑶海"]),
        ("高新区", ["高新区", "合肥高新"]),
        ("经开区", ["经开区", "合肥经开"]),
        ("新站区", ["新站"]),
        ("安徽省级", ["安徽省教育厅", "省统考", "全省中小学"]),
    ]
    # 优先按标题判定，避免全市汇总公告因正文含多区县被误判成单一区县
    for name, kws in regions:
        if any(k in title for k in kws):
            return name
    if any(k in title for k in ["合肥市", "全市", "各县区", "报名情况"]):
        return "合肥全市"
    for name, kws in regions:
        if any(k in body for k in kws):
            return name
    return default_region


def extract_deadline(text: str) -> Tuple[str, str]:
    """抽取报名/缴费/确认/笔试等截止日期（YYYY-MM-DD）。"""
    patterns = [
        (r"报名[^。\n]{0,25}?至\s*(202[6-9])年(\d{1,2})月(\d{1,2})日", "报名截止"),
        (r"缴费[^。\n]{0,25}?至\s*(202[6-9])年(\d{1,2})月(\d{1,2})日", "缴费截止"),
        (r"截止[时间日期为：:]*\s*(202[6-9])年(\d{1,2})月(\d{1,2})日", "截止"),
        (r"笔试时间[为：:]*\s*(202[6-9])年(\d{1,2})月(\d{1,2})日", "笔试"),
        (r"资格复审[^。\n]{0,20}?(202[6-9])年(\d{1,2})月(\d{1,2})日", "资格复审"),
        (r"面试[^。\n]{0,20}?(202[6-9])年(\d{1,2})月(\d{1,2})日", "面试"),
    ]
    for pat, label in patterns:
        m = re.search(pat, text)
        if m:
            y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
            try:
                dt = date(y, mo, d)
                return dt.strftime("%Y-%m-%d"), label
            except ValueError:
                pass
    return "", ""


def extract_publish_date(text: str) -> str:
    m = re.search(r"(202[4-9])[-./年](\d{1,2})[-./月](\d{1,2})", text)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return datetime.now().strftime("%Y-%m-%d")


def evaluate_item(item: Dict[str, Any], profile: Dict[str, Any] | None = None) -> Dict[str, Any]:
    """对单条公告进行资格排雷、舒适度评级、红黄蓝灯分级、白话摘要生成。"""
    if profile is None:
        profile = load_profile()

    title = item.get("title", "").strip()
    body = item.get("raw_text", "").strip()
    chem_positions = item.get("chem_positions", [])
    full_text = f"{title}\n{body}"

    region = detect_region(title, body, item.get("region", "合肥全市"))
    pub_date = item.get("published_at") or extract_publish_date(full_text)
    deadline, deadline_label = extract_deadline(full_text)

    # 1. 分类判定（正式编 / 事业编D类 / 编外民办 / 政策大纲 / 参考资讯）
    category = "info"
    if any(k in full_text for k in ["编外", "校聘", "聘任制", "民办", "代课", "劳务派遣", "百花中学", "大志中学"]):
        category = "contract"
    elif any(k in full_text for k in ["事业单位", "D类", "职测", "综应"]):
        category = "d_class"
    elif any(k in full_text for k in ["大纲", "政策", "通知", "工作意见", "时间安排"]) and "招聘公告" not in title:
        category = "policy"
    elif any(k in full_text for k in ["新任教师", "公开招聘", "教师招聘", "教师招考", "笔试成绩", "资格复审", "面试", "报名情况", "拟聘", "体检", "岗位表"]):
        category = "formal"

    # 2. 资格自动核验（本科应用化学 070302 + 硕士物理化学 070304 + 高中化学教资）
    eligibility = "check"
    eligibility_reason = "请点原文核对具体岗位表"
    hard_excludes = profile["filtering"]["hard_exclude_patterns"]
    fold_kws = profile["filtering"]["fold_keywords"]
    noise_kws = profile["filtering"]["noise_marketing_keywords"]

    is_hard_excluded = any(re.search(p, full_text) for p in hard_excludes)
    is_folded = any(k in title for k in fold_kws) and ("化学" not in full_text)
    is_marketing = sum(1 for k in noise_kws if k in full_text) >= 2

    if is_hard_excluded:
        eligibility = "excluded"
        eligibility_reason = "排雷：仅限本科化学(070301)，不认应用化学(070302)"
    elif any(k in title for k in ["骨干教师引进", "公费师范生", "特级教师"]):
        eligibility = "excluded"
        eligibility_reason = "门槛不符（需博士/中级职称省奖或部属公费师范生）"
    elif "应用化学" in full_text or "070302" in full_text or "化学类" in full_text or "0703" in full_text or "不限本科" in full_text:
        eligibility = "eligible"
        eligibility_reason = "符合：应用化学(070302) + 物理化学硕士(0703) + 高中化学教资"
    elif "高中化学" in full_text or "中学化学" in full_text or "初中化学" in full_text or len(chem_positions) > 0:
        eligibility = "eligible"
        eligibility_reason = "含化学岗，硕士+高中化学教资大概率可报（仍需核对岗位表）"

    # 3. 舒适度评级
    prefs = profile["preference_tiers"]
    comfort_tier = "normal"
    comfort_stars = 0
    comfort_note = ""
    if any(k in full_text for k in prefs["high_pressure_warning"]["keywords"]):
        comfort_tier = "warning"
        comfort_stars = 1
        comfort_note = prefs["high_pressure_warning"]["note"]
    elif any(k in full_text for k in prefs["tier1_preferred"]["keywords"]):
        comfort_tier = "tier1"
        comfort_stars = 3
        comfort_note = prefs["tier1_preferred"]["note"]
    elif any(k in full_text for k in prefs["tier2_comfort_city"]["keywords"]):
        comfort_tier = "tier2"
        comfort_stars = 2
        comfort_note = prefs["tier2_comfort_city"]["note"]
    elif any(k in full_text for k in prefs["tier3_backup"]["keywords"]):
        comfort_tier = "tier3"
        comfort_stars = 1
        comfort_note = prefs["tier3_backup"]["note"]

    # 4. 红/黄/蓝/折叠 分级与打分
    score = 0
    has_chem = ("化学" in full_text) or (len(chem_positions) > 0)
    is_hefei = any(k in full_text for k in ["合肥", "肥西", "肥东", "长丰", "巢湖", "庐江", "包河", "蜀山", "庐阳", "瑶海", "高新", "经开", "新站"])
    is_anhui_policy = ("安徽" in full_text and any(k in full_text for k in ["大纲", "统考", "新任教师", "教师资格"]))

    if item.get("source_tier") == "T1_CORE":
        score += 30
    elif item.get("source_tier") == "T1_DISTRICT":
        score += 22
    elif item.get("source_tier") == "T2_WECHAT":
        score += 18
    else:
        score += 12

    if is_hefei:
        score += 25
    elif is_anhui_policy:
        score += 18

    if has_chem:
        score += 30
    if category == "formal":
        score += 20
    elif category in ("policy", "d_class"):
        score += 12
    elif category == "contract":
        score += 8

    days_left = None
    if deadline:
        try:
            days_left = (date.fromisoformat(deadline) - date.today()).days
        except ValueError:
            days_left = None

    if is_folded or is_marketing or (not is_hefei and not is_anhui_policy):
        level = "folded"
    elif eligibility == "excluded":
        level = "folded"
    elif (
        (category == "formal" and is_hefei and has_chem)
        or (category == "formal" and is_hefei and any(k in title for k in ["公开招聘公告", "招聘公告", "报名情况", "各县区公告合集", "笔试成绩", "资格复审", "专业测试", "面试通知"]))
        or (is_anhui_policy and "大纲" in title)
        or (days_left is not None and 0 <= days_left <= 5 and is_hefei)
    ):
        level = "red"
        score += 25
    elif (category in ("formal", "d_class", "policy") and (is_hefei or is_anhui_policy)) or (category == "contract" and has_chem):
        level = "yellow"
    else:
        level = "green"

    # 5. 生成白话行动摘要（不依赖外部 API 即可稳定产出清晰结论）
    parts: List[str] = []
    if has_chem and chem_positions:
        parts.append(f"附件已自动解析出 {len(chem_positions)} 条化学相关岗位")
    elif has_chem:
        parts.append("正文提及化学学科岗位/考情")
    elif category == "formal":
        parts.append("合肥教师编正式招考重要通告（含多学科，建议点开核对化学岗）")
    elif category == "d_class":
        parts.append("事业单位招考动态（可作正式编备选通道）")
    elif category == "contract":
        parts.append("编外/民办校招动态（可作入行积累经历跳板）")
    elif category == "policy":
        parts.append("省/市教育招考政策或考试大纲动态")
    else:
        parts.append("招考参考资讯")

    if deadline:
        parts.append(f"关键节点：{deadline_label} {deadline}")
    if comfort_tier == "tier1":
        parts.append("命中舒适首选池（低竞争/寒暑假完整）")
    elif comfort_tier == "tier2":
        parts.append("命中舒适市直梯队（薪资高/压力适中）")
    elif comfort_tier == "warning":
        parts.append("注意：涉及高压名校，结合自身预期权衡")

    summary = "；".join(parts) + "。"

    out = dict(item)
    out.update(
        {
            "dedup_key": item.get("dedup_key") or make_dedup_key(title, item.get("source_tier", "")),
            "region": region,
            "published_at": pub_date,
            "summary": summary,
            "level": level,
            "category": category,
            "eligibility": eligibility,
            "eligibility_reason": eligibility_reason,
            "comfort_tier": comfort_tier,
            "comfort_stars": comfort_stars,
            "comfort_note": comfort_note,
            "deadline": deadline,
            "deadline_label": deadline_label,
            "chem_count": len(chem_positions),
            "chem_positions": chem_positions,
            "score": score,
        }
    )
    return out
