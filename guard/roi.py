"""The business-case calculator, copied from event/number-guard/index.html (6 Dec 2026).

EVERY input is an assumption, not a published Saudi figure. The note on each input says where its
starting value comes from. The dashboard's ROI panel and the docs read these same numbers.
"""
SWAP_COST_SAR = 50
BUILD_COST_SAR = 2_500_000
RUN_COST_SAR = 1_500_000

CASES = {
    "low":  {"rel": 4.3, "prob": 3,  "contacts": 2,   "cpc": 20, "swap": 10, "churn": 3, "ltv": 1000, "prev": 50,
             "pNum": 1, "checks": 40,  "pChk": 0.05},
    "mid":  {"rel": 6.5, "prob": 7,  "contacts": 2.5, "cpc": 22, "swap": 15, "churn": 5, "ltv": 1200, "prev": 60,
             "pNum": 1, "checks": 120, "pChk": 0.05},
    "high": {"rel": 8.6, "prob": 10, "contacts": 3,   "cpc": 25, "swap": 20, "churn": 8, "ltv": 1500, "prev": 70,
             "pNum": 1, "checks": 300, "pChk": 0.05},
}

INPUTS = [  # key, label, source note
    ("rel", "Numbers released for resale a year (millions)",
     "Assumption: about 6%, 10%, 13% of CST's 68.2m mobile subscriptions (Al Watan, 12 May 2025)"),
    ("prob", "% of recycled numbers that cause a support case", "Assumption; Which? (UK, 2024) found 7% had problems"),
    ("contacts", "Contacts per case (900, app, branch)", "Assumption"),
    ("cpc", "Cost per contact (SAR)", "Assumption"),
    ("swap", "% of cases that end in a number swap (SAR 50 each)", "Assumption"),
    ("churn", "% of affected new customers who leave in month one", "Assumption"),
    ("ltv", "Value of a lost customer (SAR)", "Assumption: about SAR 50 a month for 2 years"),
    ("prev", "% of cases CleanLine prevents", "Assumption; to measure in a pilot"),
    ("pNum", "Price to operator per number screened (SAR)", "Our price (assumption)"),
    ("checks", "Recycled-number API checks a year (millions)",
     "Assumption, and upside only: the operator's return does not depend on it. The US FCC database had 240.7m "
     "queries in its first year, for the whole US market"),
    ("pChk", "Price per API check (SAR)", "Our price (assumption)"),
]


def cost_per_case(c):
    return c["contacts"] * c["cpc"] + c["swap"] / 100 * SWAP_COST_SAR + c["churn"] / 100 * c["ltv"]


def calc(c):
    rel = c["rel"] * 1e6
    cases = rel * c["prob"] / 100
    service = cases * c["contacts"] * c["cpc"]
    swap = cases * c["swap"] / 100 * SWAP_COST_SAR
    churn = cases * c["churn"] / 100 * c["ltv"]
    cost = service + swap + churn
    saved = cost * c["prev"] / 100
    op_pays = rel * c["pNum"]
    api_rev = c["checks"] * 1e6 * c["pChk"]
    revenue = op_pays + api_rev
    return {"cases": round(cases), "cost_per_case": round(cost_per_case(c), 1), "problem_cost": round(cost),
            "operator_saves": round(saved), "operator_pays": round(op_pays),
            "operator_return": round(saved / op_pays, 1) if op_pays else None,
            "api_revenue": round(api_rev), "revenue": round(revenue),
            "year_one_margin": round(revenue - BUILD_COST_SAR - RUN_COST_SAR)}


def table():
    return {name: {"inputs": c, "outputs": calc(c)} for name, c in CASES.items()}


if __name__ == "__main__":
    for name, row in table().items():
        print(name, row["outputs"])
