"""The kinds of unwanted messages and calls that follow a cancelled number to its next owner.

The guard is about SPAM. Banks, government services, wallets and login codes are out of scope
(team decision, 8 Dec 2026).

`weight` is how much one active sender of this kind would bother the new owner
(0 = harmless, 1 = certain). Assumptions: tune these with the team.
`high_risk` kinds must also stay quiet for a set period before the number is sold.
"""

CATEGORIES = {
    "marketing":  {"en": "Marketing / spam",         "ar": "تسويق ورسائل مزعجة",   "weight": 0.35, "high_risk": True,  "icon": "📢"},
    "debt":       {"en": "Debt collection",          "ar": "تحصيل ديون",           "weight": 0.40, "high_risk": True,  "icon": "📞"},
    "commerce":   {"en": "Delivery / shopping",      "ar": "توصيل وتسوق",          "weight": 0.20, "high_risk": False, "icon": "📦"},
    "services":   {"en": "Utilities / clinics / schools", "ar": "خدمات وعيادات ومدارس", "weight": 0.15, "high_risk": False, "icon": "💡"},
    "unknown":    {"en": "Unknown",                  "ar": "غير معروف",            "weight": 0.10, "high_risk": False, "icon": "❔"},
    "personal":   {"en": "Personal contacts",        "ar": "معارف شخصيون",         "weight": 0.08, "high_risk": False, "icon": "👤"},
}

CATEGORY_KEYS = list(CATEGORIES)
HIGH_RISK = {k for k, v in CATEGORIES.items() if v["high_risk"]}
