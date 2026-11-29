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


def extract_publish_date(text: str, url: str = "") -> str:
    # 1. 优先匹配文本中明确带年月日的日期
    m = re.search(r"(202[4-9])[-./年](\d{1,2})[-./月](\d{1,2})", text)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).strftime("%Y-%m-%d")
        except ValueError:
            pass
    # 2. 尝试从 URL 中提取 /2026/1019/ 或 /20261019/
    if url:
        m_url = re.search(r"/(202[4-9])[/-]?(\d{2})[/-]?(\d{2})/", url)
        if m_url:
            try:
                return date(int(m_url.group(1)), int(m_url.group(2)), int(m_url.group(3))).strftime("%Y-%m-%d")
            except ValueError:
                pass
    # 3. 抽不到明确日期时绝不伪造“今天”，返回空字符串
    return ""


def is_stale_item(title: str, pub_date: str, deadline: str, max_age_days: int = 45) -> Tuple[bool, str]:
    """判断条目是否属于往期历史/已过期，防止旧公告霸占“今日前沿”首屏。"""
    today = date.today()

    # 1. 明确截止日期已过
    if deadline:
        try:
            if date.fromisoformat(deadline) < today:
                return True, f"已过截止日({deadline})"
        except ValueError:
            pass

    # 2. 标题明确标注往年（2024/2025）或当年上半年（当现在已 ≥ 10 月）
    if any(y in title for y in ("2023年", "2024年", "2025年")):
        return True, "往年历史公告"
    if today.month >= 10 and "2026年度上半年" in title:
        return True, "往期上半年公告"

    # 3. 发布日期距今超过 max_age_days（默认 45 天）
    if pub_date:
        try:
            age = (today - date.fromisoformat(pub_date)).days
            if age > max_age_days:
                return True, f"发布已超 {age} 天"
        except ValueError:
            pass

    return False, ""


def evaluate_item(item: Dict[str, Any], profile: Dict[str, Any] | None = None) -> Dict[str, Any]:
    """对单条公告进行资格排雷、舒适度评级、红黄蓝灯分级、白话摘要生成。"""
    if profile is None:
        profile = load_profile()

    title = item.get("title", "").strip()
    body = item.get("raw_text", "").strip()
    chem_positions = item.get("chem_positions", [])
    full_text = f"{title}\n{body}"

    region = detect_region(title, body, item.get("region", "合肥全市"))
    pub_date = item.get("published_at") or extract_publish_date(full_text, item.get("url", ""))
    deadline, deadline_label = extract_deadline(full_text)
    stale, stale_reason = is_stale_item(title, pub_date, deadline, max_age_days=45)

    # 1. 严格区分：合肥/安徽教师考编主赛道 vs 其他招考参考（国企/普通事业编/非招考通知）
    other_cities = ["蚌埠", "亳州", "灵璧", "芜湖", "马鞍山", "安庆", "阜阳", "宿州", "六安", "宣城", "淮南", "淮北", "铜陵", "池州", "黄山", "滁州"]
    is_other_city = any(c in title for c in other_cities) and ("合肥" not in title)

    teacher_subject_kws = ["教师", "教招", "招教", "考编", "新任教师", "高中化学", "初中化学", "中学化学", "化学教师", "教资", "教师资格", "特岗", "中小学"]
    exam_action_kws = ["招聘", "招考", "公开招聘", "大纲", "统考", "笔试", "面试", "资格复审", "拟聘", "拟录", "录用", "体检", "补检", "考察", "递补", "报名", "编外", "校聘", "岗位", "教师资格考试", "教师资格认定"]
    campus_admin_noise = ["辩论赛", "培训交流", "教学实践能力评比", "职称评审", "专业技术资格", "助学金", "摸底表", "招标", "采购", "足球", "田径", "社区教育", "诵写讲", "巡视", "涉外经济职业学院", "银龄讲学", "优秀教师定向培养"]

    has_teacher_subject = any(k in title for k in teacher_subject_kws) or ("化学" in title)
    has_exam_action = any(k in title for k in exam_action_kws)
    is_campus_noise = any(k in title for k in campus_admin_noise)
    is_teacher_exam_core = has_teacher_subject and has_exam_action and (not is_campus_noise) and (not is_other_city)

    # 分类判定：formal(教师正式编) / contract(编外民办) / policy(教师政策大纲/教资) / other_job(其他招考参考) / info
    category = "other_job"
    if is_teacher_exam_core:
        if any(k in full_text for k in ["编外", "校聘", "聘任制", "民办", "代课", "劳务派遣", "百花中学", "大志中学"]):
            category = "contract"
        elif any(k in title for k in ["大纲", "教师资格", "教资", "政策", "工作意见", "时间安排"]):
            category = "policy"
        else:
            category = "formal"
    elif any(k in title for k in ["事业单位", "D类", "国有企业", "国企", "重点企业", "高层次人才", "遴选", "选调", "公务员"]):
        category = "other_job"
    else:
        category = "info"

    non_edu_noise = is_campus_noise or is_other_city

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

    if is_folded or is_marketing or non_edu_noise or (not is_hefei and not is_anhui_policy):
        level = "folded"
    elif eligibility == "excluded":
        level = "folded"
    elif category == "other_job":
        # 非教师类综合招考（国企/普通事业编/高校行政等）绝不进首页，统一隔离至「其他招考参考」板块
        level = "other" if not stale else "folded"
    elif not is_teacher_exam_core:
        level = "folded"
    elif stale:
        # 往期/已过期教师公告自动沉降到 history 往期档案
        level = "history"
    elif not pub_date:
        level = "green"
    elif (
        (category == "formal" and is_hefei and has_chem)
        or (category == "formal" and is_hefei and any(k in title for k in ["公开招聘公告", "招聘公告", "报名情况", "各县区公告合集", "笔试成绩", "资格复审", "专业测试", "面试通知"]))
        or (is_anhui_policy and "大纲" in title)
        or (days_left is not None and 0 <= days_left <= 5 and is_hefei)
    ):
        level = "red"
        score += 25
    elif category in ("formal", "policy", "contract"):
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
