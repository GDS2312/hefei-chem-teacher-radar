"""考生画像匹配、专业代码排雷、四层信息定位（紧急/重点通知/仅供参考/长期原则）与精准事实提炼引擎。"""
from __future__ import annotations

import hashlib
import re
from datetime import date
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
        ("市直", ["市直", "合肥一中", "合肥二中", "合肥三中", "合肥四中", "合肥五中", "合肥六中", "合肥七中", "合肥八中", "合肥九中", "合肥十中", "一六八", "实验高级中学", "第三十五中学"]),
        ("包河区", ["包河"]),
        ("蜀山区", ["蜀山"]),
        ("庐阳区", ["庐阳"]),
        ("瑶海区", ["瑶海"]),
        ("高新区", ["高新区", "合肥高新", "中科大附中"]),
        ("经开区", ["经开区", "合肥经开", "经济技术开发区"]),
        ("新站区", ["新站"]),
        ("安徽省级", ["安徽省教育厅", "省统考", "全省中小学", "安徽省"]),
    ]
    for name, kws in regions:
        if any(k in title for k in kws):
            return name
    if any(k in title for k in ["合肥市", "全市", "各县区", "报名情况"]):
        return "合肥全市"
    for name, kws in regions:
        if any(k in body[:1500] for k in kws):
            return name
    return default_region


def extract_deadline(text: str) -> Tuple[str, str]:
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
                return date(y, mo, d).strftime("%Y-%m-%d"), label
            except ValueError:
                pass
    return "", ""


def extract_publish_date(text: str, url: str = "") -> str:
    m = re.search(r"(202[4-9])[-./年](\d{1,2})[-./月](\d{1,2})", text)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).strftime("%Y-%m-%d")
        except ValueError:
            pass
    if url:
        m_url = re.search(r"/(202[4-9])[/-]?(\d{2})[/-]?(\d{2})/", url)
        if m_url:
            try:
                return date(int(m_url.group(1)), int(m_url.group(2)), int(m_url.group(3))).strftime("%Y-%m-%d")
            except ValueError:
                pass
    return ""


def is_stale_item(title: str, pub_date: str, deadline: str, max_age_days: int = 45) -> Tuple[bool, str]:
    today = date.today()
    if deadline:
        try:
            if date.fromisoformat(deadline) < today:
                return True, f"已过截止日({deadline})"
        except ValueError:
            pass
    if any(y in title for y in ("2022年", "2023年", "2024年", "2025年")):
        return True, "往年历史公告"
    if today.month >= 10 and "2026年度上半年" in title:
        return True, "往期上半年公告"
    if pub_date:
        try:
            age = (today - date.fromisoformat(pub_date)).days
            if age > max_age_days:
                return True, f"发布已超 {age} 天"
        except ValueError:
            pass
    return False, ""


def _build_structured_summary(
    title: str,
    body: str,
    bucket: str,
    category: str,
    has_real_chem: bool,
    chem_positions: List[Dict[str, Any]],
    eligibility_reason: str,
    deadline: str,
    deadline_label: str,
    region: str,
) -> str:
    """从原文与附件提炼真实、易懂的行动要点，杜绝千篇一律的废话模板。"""
    if chem_positions:
        schools = []
        for r in chem_positions:
            for k, v in r.items():
                if any(w in k for w in ("单位", "学校", "岗位")) and v and v not in schools:
                    schools.append(v)
                    break
        school_str = "、".join(schools[:4]) + ("等" if len(schools) > 4 else "")
        next_step = f"核对附件化学岗明细（{eligibility_reason}）" + (f"，{deadline_label} {deadline}" if deadline else "")
        return f"附件实测抽出 {len(chem_positions)} 条化学岗（涉及：{school_str or region}）。建议：{next_step}。"

    # 针对“仅供参考（录取/公示/补检/报名情况）”给出明确人话定位
    if bucket == "reference":
        if any(k in title for k in ("拟聘", "录用", "公示")):
            return f"【仅供参考 · 无需操作】{region}上一轮招聘的拟聘/录用结果公示，可用来观察该区录用节奏与进面门槛。"
        if any(k in title for k in ("补检", "体检", "考察", "递补")):
            return f"【仅供参考 · 无需操作】{region}上一轮招考的体检/补检/考察进度通知，仅作考情进度参考。"
        if "报名情况" in title or "报名人数" in title:
            return "【仅供参考 · 选岗数据】官方报名人数统计，报名季用来避开 30:1 以上扎堆岗。"
        return f"【仅供参考】{region}招考过程/结果类动态，无需立即操作。"

    # 针对“重点通知/公告”自动提取 6 要素白话事实（化学岗人数、学历、经验门槛、年龄、截止时间、建议）
    facts: List[str] = []
    if body:
        # 1) 化学岗与人数
        m_chem = re.search(r"(高中\s*化学|初中\s*化学|中学\s*化学|化学)\s*[：:|\s]*([^\s。，,；;]{0,12}?)\s*(\d+)\s*(?:名|人|\b)", body)
        if m_chem:
            facts.append(f"🧪 岗位：{m_chem.group(1).replace(' ','')} {m_chem.group(3)} 人")
        elif has_real_chem:
            facts.append("🧪 正文明确涉及化学学科")
        else:
            facts.append("🧪 正文未明确单列化学岗（建议点原文复核）")

        # 2) 学历与经验门槛
        m_deg = re.search(r"(硕士研究生及以上|研究生及以上|本科毕业生及以上|第一学历本科|本科及以上)", body)
        m_exp = re.search(r"(有?\d+年及以上(?:工作|教学|从教)经[历验]|应届毕业生|高三毕业班经验)", body)
        m_age = re.search(r"(?:年龄)?(?:不超过|在)?(\d{2})周岁以下", body)
        req_bits = []
        if m_deg:
            req_bits.append(m_deg.group(1))
        if m_exp:
            req_bits.append(f"硬门槛：{m_exp.group(1)}")
        if m_age:
            req_bits.append(f"{m_age.group(1)}周岁以下")
        if req_bits:
            facts.append("🎓 条件：" + " · ".join(req_bits))

    if category == "policy" and "大纲" in title:
        facts.append("👉 建议：合肥单招沿用省大纲，立即核对化学与教综考点变化")
    elif category == "contract":
        facts.append("👉 定位：民办/编外校招，可作攒高中教学经历跳板（非正式编制）")
    elif category == "formal":
        facts.append("👉 定位：合肥正式编制核心通告，重点盯紧报名与岗位表")

    if deadline:
        facts.append(f"⏰ {deadline_label}：{deadline}")

    if facts:
        return " ｜ ".join(facts)
    return f"{region}招考相关通知，点击原文查看详情。"


def evaluate_item(item: Dict[str, Any], profile: Dict[str, Any] | None = None) -> Dict[str, Any]:
    if profile is None:
        profile = load_profile()

    title = item.get("title", "").strip()
    body = item.get("raw_text", "").strip()
    chem_positions = item.get("chem_positions", [])
    full_text = f"{title}\n{body}"

    region = detect_region(title, body, item.get("region", "合肥全市"))
    pub_date = item.get("published_at") or extract_publish_date(full_text, item.get("url", ""))
    deadline, deadline_label = extract_deadline(full_text)
    stale, _ = is_stale_item(title, pub_date, deadline, max_age_days=45)

    # === 1. 地域与主题强白名单 ===
    other_cities = ["蚌埠", "亳州", "灵璧", "芜湖", "马鞍山", "安庆", "阜阳", "宿州", "六安", "宣城", "淮南", "淮北", "铜陵", "池州", "黄山", "滁州"]
    is_other_city = any(c in title for c in other_cities) and ("合肥" not in title)

    teacher_subject_kws = ["教师", "教招", "招教", "考编", "新任教师", "高中化学", "初中化学", "中学化学", "化学教师", "特岗", "中小学", "中学", "高中", "一中", "一六八"]
    exam_action_kws = ["招聘", "招考", "公开招聘", "大纲", "统考", "笔试", "面试", "资格复审", "拟聘", "拟录", "录用", "体检", "补检", "考察", "递补", "报名", "编外", "校聘", "岗位", "定期注册"]
    campus_admin_noise = [
        "辩论赛", "培训交流", "教学实践能力评比", "职称评审", "专业技术资格",
        "助学金", "摸底表", "招标", "采购", "足球", "田径", "社区教育", "诵写讲",
        "巡视", "涉外经济职业学院", "银龄讲学", "优秀教师定向培养", "特级教师", "学科带头人", "教坛新星",
        "备考专题", "老年大学", "兼职教师", "生活老师", "保育员", "保安", "宿管",
        "初中学业水平考试", "高中学业水平", "单报名考生", "中考", "高考报名", "招生入学",
    ]
    is_too_short_nav = len(title) <= 8
    is_vocational_task = any(k in title for k in ("职业技术学院", "任务型教师", "技师学院", "大学招聘")) and ("中学" not in title and "高中" not in title)

    # 修复 Bug 3：已持高中化学教资，普通“教资考试/教资认定/教资面试”公告一律降噪折叠（只放行“定期注册”）
    cert_held = bool(profile.get("candidate", {}).get("cert_held", True))
    is_irrelevant_cert = cert_held and ("教师资格" in title) and ("定期注册" not in title)

    has_teacher_subject = any(k in title for k in teacher_subject_kws) or ("化学" in title)
    has_exam_action = any(k in title for k in exam_action_kws)
    is_campus_noise = any(k in title for k in campus_admin_noise) or is_too_short_nav
    is_teacher_exam_core = has_teacher_subject and has_exam_action and (not is_campus_noise) and (not is_other_city) and (not is_irrelevant_cert) and (not is_vocational_task)

    # 细分：过程/结果参考类（录取/拟聘/补检/体检/报名人数）vs 通知公告类
    is_reference_type = any(k in title for k in ["拟聘", "拟录", "录用公示", "补检", "体检结果", "体检考察", "考察结果", "递补体检", "报名情况", "报名人数", "成绩发布", "总成绩"])

    # 分类
    category = "other_job"
    if is_teacher_exam_core:
        if any(k in full_text for k in ["编外", "校聘", "聘任制", "民办", "代课", "劳务派遣", "百花中学", "大志中学", "实验高级中学冬季招聘"]):
            category = "contract"
        elif any(k in title for k in ["大纲", "政策", "工作意见", "时间安排", "定期注册"]):
            category = "policy"
        else:
            category = "formal"
    elif is_vocational_task or any(k in title for k in ["事业单位", "D类", "国有企业", "国企", "重点企业", "高层次人才", "遴选", "选调", "公务员"]):
        category = "other_job"
    else:
        category = "info"

    # === 2. 修复 Bug 1：严格按原文与附件判断“是否真实命中化学” ===
    # 绝不把摘要模板里自造的“化学”算进去
    has_real_chem = (len(chem_positions) > 0) or ("化学" in title) or (bool(body) and "化学" in body)

    # === 3. 资格排雷（安农大应用化学 070302 + 安大物理化学硕士 070304 + 高中化学教资）===
    eligibility = "check"
    eligibility_reason = "通用招考公告，待核对具体学科岗位表"
    hard_excludes = profile["filtering"]["hard_exclude_patterns"]
    fold_kws = profile["filtering"]["fold_keywords"]
    noise_kws = profile["filtering"]["noise_marketing_keywords"]

    is_hard_excluded = any(re.search(p, full_text) for p in hard_excludes)
    is_folded = any(k in title for k in fold_kws) and (not has_real_chem)
    is_marketing = sum(1 for k in noise_kws if k in full_text) >= 2

    if is_hard_excluded:
        eligibility = "excluded"
        eligibility_reason = "排雷：仅限本科化学(070301)，不认应用化学(070302)"
    elif any(k in title for k in ["骨干教师引进", "公费师范生", "特级教师"]):
        eligibility = "excluded"
        eligibility_reason = "门槛不符（需博士/中级职称省奖或部属公费师范生）"
    elif has_real_chem and any(k in full_text for k in ("070302", "应用化学", "化学类", "0703", "不限本科")):
        eligibility = "eligible"
        eligibility_reason = "核验通过：符合安农大应用化学(070302)+安大物理化学硕士(0703)"
    elif has_real_chem:
        eligibility = "eligible"
        eligibility_reason = "含化学岗，硕士+高中化学教资高匹配（仍需核对是否认070302）"
    elif is_reference_type:
        eligibility = "check"
        eligibility_reason = "过程/结果公示类，仅作考情参考"

    # === 4. 修复 Bug 2：舒适度标签只对招聘公告/岗位打标，且只查标题与化学岗位学校，不误扫正文 ===
    prefs = profile["preference_tiers"]
    comfort_tier = "normal"
    comfort_stars = 0
    comfort_note = ""
    if is_teacher_exam_core and category in ("formal", "contract"):
        school_scope = title + " " + " ".join(str(r) for r in chem_positions)
        if any(k in school_scope for k in prefs["high_pressure_warning"]["keywords"]):
            comfort_tier = "warning"
            comfort_stars = 1
            comfort_note = prefs["high_pressure_warning"]["note"]
        elif any(k in school_scope for k in prefs["tier1_preferred"]["keywords"]):
            comfort_tier = "tier1"
            comfort_stars = 3
            comfort_note = prefs["tier1_preferred"]["note"]
        elif any(k in school_scope for k in prefs["tier2_comfort_city"]["keywords"]):
            comfort_tier = "tier2"
            comfort_stars = 2
            comfort_note = prefs["tier2_comfort_city"]["note"]
        elif any(k in school_scope for k in prefs["tier3_backup"]["keywords"]):
            comfort_tier = "tier3"
            comfort_stars = 1
            comfort_note = prefs["tier3_backup"]["note"]

    # === 5. 四层信息定位（level = urgent | notice | reference | history | other | folded）===
    is_hefei = any(k in (title + " " + region) for k in ["合肥", "肥西", "肥东", "长丰", "巢湖", "庐江", "包河", "蜀山", "庐阳", "瑶海", "高新", "经开", "新站", "市直"])
    is_anhui_policy = ("安徽" in title and any(k in title for k in ["大纲", "统考", "新任教师", "定期注册"]))

    days_left = None
    if deadline:
        try:
            days_left = (date.fromisoformat(deadline) - date.today()).days
        except ValueError:
            days_left = None

    score = 0
    if item.get("source_tier") == "T1_CORE":
        score += 30
    elif item.get("source_tier") == "T1_DISTRICT":
        score += 24
    elif item.get("source_tier") in ("T2_WECHAT_MIRROR", "T2_WECHAT"):
        score += 20
    else:
        score += 12
    if has_real_chem:
        score += 35
    if is_hefei:
        score += 20

    if is_folded or is_marketing or is_campus_noise or is_other_city or is_irrelevant_cert or (not is_hefei and not is_anhui_policy):
        level = "folded"
    elif eligibility == "excluded":
        level = "folded"
    elif category == "other_job":
        level = "other" if not stale else "folded"
    elif not is_teacher_exam_core:
        level = "folded"
    elif stale:
        level = "history"
    elif not pub_date:
        level = "reference" if is_reference_type else "history"
    elif is_reference_type:
        # 拟聘公示、补检公示、体检结果、往期报名情况 -> 严格归入“仅供参考”层！
        level = "reference"
    elif (
        (category == "formal" and is_hefei and has_real_chem)
        or (category == "formal" and is_hefei and any(k in title for k in ["公开招聘公告", "招聘公告", "各县区公告合集", "资格复审", "专业测试", "面试通知"]))
        or (is_anhui_policy and "大纲" in title)
        or (days_left is not None and 0 <= days_left <= 7 and is_hefei)
    ):
        level = "urgent"
        score += 30
    else:
        level = "notice"

    summary = _build_structured_summary(
        title=title,
        body=body,
        bucket=level,
        category=category,
        has_real_chem=has_real_chem,
        chem_positions=chem_positions,
        eligibility_reason=eligibility_reason,
        deadline=deadline,
        deadline_label=deadline_label,
        region=region,
    )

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
            # chem_count: 附件抽出的化学岗数；若正文/标题真实含化学但无附件表，记 -1 标志或保留 0 并由 chem_positions / raw_text 判定
            "chem_count": len(chem_positions) if chem_positions else (1 if has_real_chem else 0),
            "chem_positions": chem_positions,
            "score": score,
        }
    )
    return out
