import re
from collections import Counter

IEEE_VENUE_PATTERNS = [
    re.compile(r"ieee control systems letters", re.IGNORECASE),
    re.compile(r"l-css", re.IGNORECASE),
    re.compile(r"ieee robotics and automation letters", re.IGNORECASE),
    re.compile(r"ieee.*transactions on automatic control", re.IGNORECASE),
    re.compile(r"automatica", re.IGNORECASE),
    re.compile(r"ieee.*transactions on robotics", re.IGNORECASE),
    re.compile(r"ieee.*transactions on control systems technology", re.IGNORECASE),
    re.compile(r"ieee.*transactions on systems.? man.*cybernetics", re.IGNORECASE),
    re.compile(r"international journal of robust and nonlinear control", re.IGNORECASE),
    re.compile(r"systems.? control letters", re.IGNORECASE),
    re.compile(r"nonlinear analysis.*hybrid systems", re.IGNORECASE),
    re.compile(r"annual reviews in control", re.IGNORECASE),
    re.compile(r"ieee.*transactions on intelligent transportation", re.IGNORECASE),
    re.compile(r"ieee.*transactions on mechatronics", re.IGNORECASE),
    re.compile(r"ieee\/asme.*transactions on mechatronics", re.IGNORECASE),
    re.compile(r"ifac.*automatica", re.IGNORECASE),
    re.compile(r"conference on decision and control", re.IGNORECASE),
    re.compile(r"american control conference", re.IGNORECASE),
    re.compile(r"ieee.*conference.*robotics.*automation", re.IGNORECASE),
    re.compile(r"intelligent robots and systems", re.IGNORECASE),
    re.compile(r"robotics.? science and systems", re.IGNORECASE),
    re.compile(r"conference on robot learning", re.IGNORECASE),
    re.compile(r"european control conference", re.IGNORECASE),
    re.compile(r"ieee control systems magazine", re.IGNORECASE),
    re.compile(r"ieee access", re.IGNORECASE),
    re.compile(r"ieee.*control technology", re.IGNORECASE),
]

VENUE_LABELS = {
    "IEEE Control Systems Letters": "L-CSS",
    "IEEE Robotics and Automation Letters": "RA-L",
    "IEEE Transactions on Automatic Control": "TAC",
    "Automatica": "Automatica",
    "IEEE Transactions on Robotics": "TRO",
    "IEEE Transactions on Control Systems Technology": "TCST",
    "IEEE Trans. Systems, Man, and Cybernetics": "TSMC",
    "Int. J. Robust Nonlinear Control": "IJRNC",
    "Systems & Control Letters": "SCL",
    "Nonlinear Analysis: Hybrid Systems": "NAHS",
    "Annual Reviews in Control": "ARC",
    "CDC": "CDC",
    "ACC": "ACC",
    "ICRA": "ICRA",
    "IROS": "IROS",
    "RSS": "RSS",
    "CoRL": "CoRL",
    "ECC": "ECC",
}

REFINED_KEYWORDS = {
    "PTC": {
        "label": "Prescribed-Time Control",
        "zh": "预设时间控制",
        "terms": ["prescribed-time control", "prescribed-time", "ptc", "predefined-time control", "predefined-time"],
    },
    "FTC": {
        "label": "Fixed-Time Control",
        "zh": "固定时间控制",
        "terms": ["fixed-time control", "fixed-time"],
    },
    "FInTC": {
        "label": "Finite-Time Control",
        "zh": "有限时间控制",
        "terms": ["finite-time control", "finite-time"],
    },
    "Adaptive": {
        "label": "Adaptive CBF",
        "zh": "自适应CBF",
        "terms": ["adaptive control barrier", "adaptive cbf"],
    },
    "Robust": {
        "label": "Robust CBF",
        "zh": "鲁棒CBF",
        "terms": ["robust control barrier", "robust cbf", "robustness"],
    },
    "Safety": {
        "label": "Safety-Critical Control",
        "zh": "安全关键控制",
        "terms": ["safety-critical", "safety critical"],
    },
    "HOCBF": {
        "label": "High-Order CBF",
        "zh": "高阶CBF",
        "terms": ["high-order control barrier", "high order cbf", "hocbf"],
    },
    "ISSf": {
        "label": "Input-to-State Safety",
        "zh": "输入-状态安全",
        "terms": ["input-to-state safety", "issf", "issf-cbf"],
    },
    "Learning": {
        "label": "Learning-Based CBF",
        "zh": "基于学习的CBF",
        "terms": ["learning", "neural cbf", "reinforcement learning cbf", "rl cbf"],
    },
    "Stochastic": {
        "label": "Stochastic CBF",
        "zh": "随机CBF",
        "terms": ["stochastic cbf", "stochastic control barrier"],
    },
    "Event": {
        "label": "Event-Triggered CBF",
        "zh": "事件触发CBF",
        "terms": ["event-triggered cbf", "event triggered cbf"],
    },
    "Distributed": {
        "label": "Distributed CBF",
        "zh": "分布式CBF",
        "terms": ["distributed cbf", "distributed control barrier", "multi-agent cbf"],
    },
    "MPC": {
        "label": "MPC + CBF",
        "zh": "模型预测控制结合CBF",
        "terms": ["mpc cbf", "model predictive control barrier", "mpc-cbf"],
    },
    "CLF": {
        "label": "CLF-CBF QP",
        "zh": "CLF-CBF二次规划",
        "terms": ["clf-cbf", "clf cbf", "control lyapunov barrier"],
    },
}

def _match_refined_keyword(title: str = "", abstract: str = "", keywords: list = None) -> bool:
    if not keywords:
        return True
    text = f"{title} {abstract}".lower()
    return any(kw.lower() in text for kw in keywords)


def _get_refined_terms(key_codes: list) -> list:
    terms = []
    for code in key_codes:
        if code in REFINED_KEYWORDS:
            terms.extend(REFINED_KEYWORDS[code]["terms"])
    return terms


def _venue_matches_ieee(venue_name: str = "", journal_name: str = "") -> bool:
    combined = f"{venue_name} {journal_name}"
    if not combined.strip():
        return False
    for pattern in IEEE_VENUE_PATTERNS:
        if pattern.search(combined):
            return True
    return False


def _extract_venue_label(venue_name: str = "", journal_name: str = "") -> str:
    combined = f"{venue_name} {journal_name}".lower()

    if "control systems letters" in combined:
        return "L-CSS"
    if "robotics and automation letters" in combined:
        return "RA-L"
    if "transactions on automatic control" in combined:
        return "TAC"
    if "automatica" in combined and "conference" not in combined:
        return "Automatica"
    if "transactions on robotics" in combined:
        return "TRO"
    if "transactions on control systems technology" in combined:
        return "TCST"
    if "systems, man" in combined and "cybernetics" in combined:
        return "TSMC"
    if "robust and nonlinear" in combined:
        return "IJRNC"
    if "systems & control letters" in combined or "systems and control letters" in combined:
        return "SCL"
    if "nonlinear analysis" in combined and "hybrid" in combined:
        return "NAHS"
    if "annual reviews in control" in combined:
        return "ARC"
    if "decision and control" in combined:
        return "CDC"
    if "american control" in combined:
        return "ACC"
    if "robotics and automation" in combined and "conference" in combined:
        return "ICRA"
    if "intelligent robots and systems" in combined:
        return "IROS"
    if "robotics: science" in combined or "robotics science" in combined:
        return "RSS"
    if "robot learning" in combined:
        return "CoRL"
    if "european control" in combined:
        return "ECC"
    if "ieee access" in combined:
        return "IEEE Access"
    if "ieee transactions" in combined:
        return "IEEE Trans"
    if "ieee" in combined:
        return "IEEE"
    return venue_name or journal_name or "Unknown"


def get_refined_keywords_meta() -> list:
    return [
        {
            "code": code,
            "label": info["label"],
            "zh": info.get("zh", ""),
            "default": code == "PTC",
        }
        for code, info in REFINED_KEYWORDS.items()
    ]


def get_venue_stats(papers: list) -> list:
    venue_counter = Counter()
    for p in papers:
        label = p.get("venueLabel", "Other")
        venue_counter[label] += 1
    return venue_counter.most_common(30)
