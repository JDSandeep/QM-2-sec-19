"""Data preparation, profit logic, scenarios and goal-seeking for the
profitability decision-support app. Pure functions, no Streamlit, no disk I/O."""

from __future__ import annotations

import io
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------
REQUIRED = {
    "Order_ID": "text",
    "Order_Date": "date",
    "City": "text",
    "Category": "text",
    "Product": "text",
    "Sales_Channel": "text",
    "Campaign": "text",
    "Units": "num",
    "Discount_Pct": "num",
    "Gross_Sales_INR": "num",
    "Net_Sales_INR": "num",
    "Unit_Cost_INR": "num",
    "Delivery_Cost_INR": "num",
    "Return_Handling_Cost_INR": "num",
    "Returned": "yesno",
}
OPTIONAL = {
    "Order_Hour": "num",
    "List_Price_INR": "num",
    "Delivery_Distance_km": "num",
    "Promised_Delivery_Hours": "num",
    "Actual_Delivery_Hours": "num",
    "Return_Reason": "text",
    "Customer_Rating": "num",
    "Contribution_Profit_INR": "num",
}
DIMENSIONS = ["Category", "Product", "City", "Sales_Channel", "Campaign"]

# Common alternative spellings of the same Indian city. A cleaning rule only;
# no analysis depends on which cities are present.
CITY_ALIASES = {
    "bangalore": "Bengaluru", "bengaluru": "Bengaluru",
    "bombay": "Mumbai", "calcutta": "Kolkata", "madras": "Chennai",
    "gurgaon": "Gurugram", "new delhi": "Delhi", "poona": "Pune",
}

MAX_BYTES = 50 * 1024 * 1024


class DataError(ValueError):
    """Raised with a user-facing message when an upload cannot be analysed."""


@dataclass
class PrepReport:
    rows_in: int = 0
    rows_out: int = 0
    notes: list[str] = field(default_factory=list)
    profit_check_max_diff: float | None = None


# ---------------------------------------------------------------------------
# Loading & cleaning
# ---------------------------------------------------------------------------
def load_csv(raw: bytes) -> pd.DataFrame:
    if not raw:
        raise DataError("The file is empty.")
    if len(raw) > MAX_BYTES:
        raise DataError("The file is larger than 50 MB. Please upload a smaller extract.")
    try:
        df = pd.read_csv(io.BytesIO(raw))
    except UnicodeDecodeError:
        try:
            df = pd.read_csv(io.BytesIO(raw), encoding="latin-1")
        except Exception as exc:  # noqa: BLE001
            raise DataError(f"Could not read the file as CSV ({exc}).") from exc
    except pd.errors.EmptyDataError as exc:
        raise DataError("The file has no data.") from exc
    except Exception as exc:  # noqa: BLE001
        raise DataError(f"Could not read the file as CSV ({type(exc).__name__}).") from exc
    if df.empty:
        raise DataError("The file has column headers but no order rows.")
    return df


def prepare(df_in: pd.DataFrame) -> tuple[pd.DataFrame, PrepReport]:
    rep = PrepReport(rows_in=len(df_in))
    df = df_in.copy()
    df.columns = [str(c).strip() for c in df.columns]

    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise DataError(
            "This file is missing required column(s): " + ", ".join(missing)
            + ". The app expects the standard order export with columns: "
            + ", ".join(REQUIRED) + "."
        )

    # Text columns
    for c, kind in {**REQUIRED, **OPTIONAL}.items():
        if c in df.columns and kind == "text":
            df[c] = df[c].astype("string").str.strip()
    df["Order_ID"] = df["Order_ID"].fillna("")
    for c in DIMENSIONS:
        df[c] = df[c].fillna("Unknown").replace("", "Unknown")
    before = df["City"].copy()
    df["City"] = df["City"].map(lambda s: CITY_ALIASES.get(str(s).lower(), str(s)))
    changed = (before != df["City"]).sum()
    if changed:
        rep.notes.append(f"Standardised {changed:,} city names written in alternative spellings (e.g. Bangalore → Bengaluru).")
    if "Return_Reason" in df.columns:
        df["Return_Reason"] = df["Return_Reason"].fillna("")

    # Numbers
    for c, kind in {**REQUIRED, **OPTIONAL}.items():
        if c in df.columns and kind == "num":
            df[c] = pd.to_numeric(df[c], errors="coerce")

    # Dates
    df["Order_Date"] = pd.to_datetime(df["Order_Date"], errors="coerce").dt.normalize()

    # Returned flag
    flag = df["Returned"].astype("string").str.strip().str.lower()
    mapping = {"yes": True, "y": True, "true": True, "1": True,
               "no": False, "n": False, "false": False, "0": False}
    df["Is_Returned"] = flag.map(mapping)

    core_num = ["Units", "Discount_Pct", "Gross_Sales_INR", "Net_Sales_INR",
                "Unit_Cost_INR", "Delivery_Cost_INR", "Return_Handling_Cost_INR"]
    bad = (df[core_num].isna().any(axis=1) | df["Order_Date"].isna() | df["Is_Returned"].isna()
           | (df["Units"] <= 0) | (df[core_num].drop(columns="Units") < 0).any(axis=1)
           | (df["Discount_Pct"] > 100))
    if bad.any():
        rep.notes.append(f"Excluded {int(bad.sum()):,} rows with missing/invalid dates, amounts, units or return flags.")
    df = df.loc[~bad].copy()

    dup = df.duplicated()
    if dup.any():
        rep.notes.append(f"Removed {int(dup.sum()):,} exact duplicate rows.")
        df = df.loc[~dup]
    dup_id = (df["Order_ID"] != "") & df["Order_ID"].duplicated()
    if dup_id.any():
        rep.notes.append(f"Note: {int(dup_id.sum()):,} rows share an Order_ID with another row (kept, treated as separate lines).")

    if df.empty:
        raise DataError("No valid order rows remain after cleaning. Please check the file's contents.")

    if "Customer_Rating" in df.columns:
        out = ~df["Customer_Rating"].between(1, 5) & df["Customer_Rating"].notna()
        if out.any():
            rep.notes.append(f"Ignored {int(out.sum()):,} customer ratings outside 1–5.")
            df.loc[out, "Customer_Rating"] = np.nan
    if {"Promised_Delivery_Hours", "Actual_Delivery_Hours"} <= set(df.columns):
        late = (df["Actual_Delivery_Hours"] > df["Promised_Delivery_Hours"]).astype(float)
        late[df["Actual_Delivery_Hours"].isna() | df["Promised_Delivery_Hours"].isna()] = np.nan
        df["Is_Late"] = late  # 1.0 late, 0.0 on time, NaN unknown
        df["Delay_Hours"] = (df["Actual_Delivery_Hours"] - df["Promised_Delivery_Hours"]).clip(lower=0)

    # Financial build-up
    df["COGS"] = df["Unit_Cost_INR"] * df["Units"]
    df["Discount_Amt"] = df["Gross_Sales_INR"] - df["Net_Sales_INR"]
    df["Realised_Revenue"] = np.where(df["Is_Returned"], 0.0, df["Net_Sales_INR"])
    df["Refunded_Sales"] = np.where(df["Is_Returned"], df["Net_Sales_INR"], 0.0)
    df["Profit"] = profit_formula(df["Realised_Revenue"], df["COGS"], df["Delivery_Cost_INR"],
                                  np.where(df["Is_Returned"], df["Return_Handling_Cost_INR"], 0.0))
    if "Contribution_Profit_INR" in df.columns and df["Contribution_Profit_INR"].notna().any():
        diff = (df["Profit"] - df["Contribution_Profit_INR"]).abs()
        rep.profit_check_max_diff = float(diff.max())
        n_off = int((diff > 1).sum())
        if n_off:
            rep.notes.append(f"{n_off:,} rows' Contribution_Profit_INR differs from the recomputed figure by more than ₹1; "
                             "the app uses the recomputed figure for consistency.")
    df["Discount_Band"] = pd.cut(df["Discount_Pct"], [-0.01, 10, 20, 30, 40, 100],
                                 labels=["0–10%", "10–20%", "20–30%", "30–40%", "40%+"])
    rep.rows_out = len(df)
    return df.reset_index(drop=True), rep


def profit_formula(realised_rev, cogs, delivery, return_handling):
    """Contribution profit per order.

    Kept order:     net sales − product cost − delivery cost
    Returned order: 0 − product cost − delivery cost − return handling
    (refunded sales give no revenue; returned goods are treated as written off,
    which matches how the source system computes Contribution_Profit_INR.)
    """
    return realised_rev - cogs - delivery - return_handling


# ---------------------------------------------------------------------------
# KPIs
# ---------------------------------------------------------------------------
def kpis(df: pd.DataFrame) -> dict:
    n = len(df)
    if n == 0:
        return {}
    rev = df["Realised_Revenue"].sum()
    profit = df["Profit"].sum()
    out = {
        "orders": n,
        "units": df["Units"].sum(),
        "gross_sales": df["Gross_Sales_INR"].sum(),
        "discounts": df["Discount_Amt"].sum(),
        "net_sales": df["Net_Sales_INR"].sum(),
        "refunds": df["Refunded_Sales"].sum(),
        "realised_revenue": rev,
        "cogs": df["COGS"].sum(),
        "delivery": df["Delivery_Cost_INR"].sum(),
        "return_handling": df.loc[df["Is_Returned"], "Return_Handling_Cost_INR"].sum(),
        "profit": profit,
        "margin": profit / rev if rev else np.nan,
        "return_rate": df["Is_Returned"].mean(),
        "avg_discount": df["Discount_Amt"].sum() / df["Gross_Sales_INR"].sum() if df["Gross_Sales_INR"].sum() else np.nan,
        "loss_orders": (df["Profit"] < 0).mean(),
    }
    out["cost_of_returns"] = -df.loc[df["Is_Returned"], "Profit"].sum()
    if "Customer_Rating" in df:
        out["rating"] = df["Customer_Rating"].mean()
    if "Is_Late" in df:
        out["late_rate"] = df["Is_Late"].astype(float).mean()
    return out


def segment_table(df: pd.DataFrame, by: str) -> pd.DataFrame:
    agg = {"Orders": ("Order_ID", "size"), "Net_Sales": ("Net_Sales_INR", "sum"),
           "Revenue": ("Realised_Revenue", "sum"), "Profit": ("Profit", "sum"),
           "Return_Rate": ("Is_Returned", "mean"), "Avg_Discount_Pct": ("Discount_Pct", "mean")}
    if "Is_Late" in df:
        agg["Late_Rate"] = ("Is_Late", lambda s: s.astype(float).mean())
    if "Customer_Rating" in df:
        agg["Avg_Rating"] = ("Customer_Rating", "mean")
    t = df.groupby(by, observed=True).agg(**agg)
    t["Margin"] = t["Profit"] / t["Revenue"].replace(0, np.nan)
    t["Profit_Share"] = t["Profit"] / df["Profit"].sum() if df["Profit"].sum() else np.nan
    return t.sort_values("Profit")


# ---------------------------------------------------------------------------
# Insights (computed, never hard-coded)
# ---------------------------------------------------------------------------
def fmt_inr(x: float) -> str:
    sign = "−" if x < 0 else ""
    x = abs(x)
    if x >= 1e7:
        return f"{sign}₹{x/1e7:.2f} Cr"
    if x >= 1e5:
        return f"{sign}₹{x/1e5:.2f} L"
    return f"{sign}₹{x:,.0f}"


def insights(df: pd.DataFrame) -> list[str]:
    out: list[str] = []
    k = kpis(df)
    if not k or len(df) < 30:
        return ["Too few orders in the current selection to draw reliable conclusions."]
    out.append(f"Of {fmt_inr(k['gross_sales'])} gross sales, {fmt_inr(k['discounts'])} ({k['avg_discount']:.0%}) is given away as discounts "
               f"and {fmt_inr(k['refunds'])} is refunded on returns, leaving {fmt_inr(k['realised_revenue'])} of realised revenue "
               f"and {fmt_inr(k['profit'])} contribution profit ({k['margin']:.1%} margin).")
    if k["return_rate"] > 0:
        s = (f"Returns are a major profit leak: {k['return_rate']:.1%} of orders come back and they cost "
             f"{fmt_inr(k['cost_of_returns'])} in written-off product, delivery and handling.")
        cat = df.groupby("Category", observed=True)["Is_Returned"].agg(["mean", "size"])
        cat = cat[cat["size"] >= 30]
        if len(cat) >= 2 and cat["mean"].max() > 1.5 * k["return_rate"]:
            s += f" {cat['mean'].idxmax()} stands out with a {cat['mean'].max():.0%} return rate."
        out.append(s)
    bands = segment_table(df, "Discount_Band")
    bands = bands[bands["Orders"] >= 20]
    if len(bands) >= 2:
        worst = bands["Margin"].idxmin(); best = bands["Margin"].idxmax()
        neg = bands[bands["Profit"] < 0]
        msg = (f"Margin falls with discount depth: {best} discounts earn {bands.loc[best, 'Margin']:.0%} margin, "
               f"{worst} discounts earn {bands.loc[worst, 'Margin']:.0%}")
        if bands.loc[worst, "Return_Rate"] > 1.5 * k["return_rate"]:
            msg += f" and are returned {bands.loc[worst, 'Return_Rate']:.0%} of the time"
        msg += "."
        if len(neg):
            msg += f" Orders in the {', '.join(map(str, neg.index))} band(s) lose {fmt_inr(-neg['Profit'].sum())} in total."
        out.append(msg)
    for dim in ["Campaign", "Category", "Sales_Channel", "City"]:
        t = segment_table(df, dim)
        t = t[t["Orders"] >= 30]
        if len(t) < 2:
            continue
        lo, hi = t["Margin"].idxmin(), t["Margin"].idxmax()
        spread = t.loc[hi, "Margin"] - t.loc[lo, "Margin"]
        if spread < 0.05:
            out.append(f"{dim.replace('_', ' ')} is not a major driver: margins range only from {t['Margin'].min():.1%} to {t['Margin'].max():.1%}.")
            continue
        drivers = []
        if t.loc[lo, "Avg_Discount_Pct"] > df["Discount_Pct"].mean() + 3:
            drivers.append(f"average discount {t.loc[lo, 'Avg_Discount_Pct']:.0f}%")
        if t.loc[lo, "Return_Rate"] > k["return_rate"] * 1.25:
            drivers.append(f"return rate {t.loc[lo, 'Return_Rate']:.0%}")
        if "Late_Rate" in t and t.loc[lo, "Late_Rate"] > k.get("late_rate", 1) + 0.05:
            drivers.append(f"late deliveries {t.loc[lo, 'Late_Rate']:.0%}")
        why = f" (associated with {', '.join(drivers)})" if drivers else ""
        out.append(f"By {dim.replace('_', ' ').lower()}: {lo} is weakest at {t.loc[lo, 'Margin']:.1%} margin{why}; "
                   f"{hi} is strongest at {t.loc[hi, 'Margin']:.1%}.")
    if "Is_Late" in df and df["Is_Late"].notna().any():
        late = df[df["Is_Late"] == True]  # noqa: E712
        ontime = df[df["Is_Late"] == False]  # noqa: E712
        if len(late) and len(ontime):
            s = f"{k['late_rate']:.0%} of orders arrive later than promised."
            if "Customer_Rating" in df:
                s += f" Late orders average {late['Customer_Rating'].mean():.2f}★ vs {ontime['Customer_Rating'].mean():.2f}★ on time"
            s += f", and are returned {late['Is_Returned'].mean():.1%} vs {ontime['Is_Returned'].mean():.1%} of the time."
            out.append(s)
    if "Return_Reason" in df:
        rr = df.loc[df["Is_Returned"] & (df["Return_Reason"] != ""), "Return_Reason"].value_counts(normalize=True)
        if len(rr):
            out.append("Top return reasons: " + ", ".join(f"{r} ({p:.0%})" for r, p in rr.head(3).items()) + ".")
    out.append("These are historical associations, not proof of cause. Use the What-if page to test interventions under stated assumptions.")
    return out


# ---------------------------------------------------------------------------
# Scenarios
# ---------------------------------------------------------------------------
@dataclass
class Scenario:
    discount_cap: float = 100.0          # max discount % allowed
    cap_campaigns: tuple = ()            # campaigns the cap applies to (empty = all)
    volume_loss_pct: float = 0.0         # % of capped orders assumed lost because of the smaller discount
    return_reduction_pct: float = 0.0    # % of returns prevented (relative)
    delivery_cost_cut_pct: float = 0.0   # % reduction in delivery cost per order
    product_cost_cut_pct: float = 0.0    # % reduction in unit cost

    def is_baseline(self) -> bool:
        return (self.discount_cap >= 100 and self.volume_loss_pct == 0 and self.return_reduction_pct == 0
                and self.delivery_cost_cut_pct == 0 and self.product_cost_cut_pct == 0)


def apply_scenario(df: pd.DataFrame, s: Scenario) -> pd.DataFrame:
    """Row-level expected values under a scenario. All levers act jointly on each
    order, so interactions are captured once and benefits are not double-counted."""
    d = pd.DataFrame(index=df.index)
    disc = df["Discount_Pct"].to_numpy(float)
    eligible = disc > s.discount_cap
    if s.cap_campaigns:
        eligible &= df["Campaign"].isin(s.cap_campaigns).to_numpy()
    # Scale the recorded net price so a 0 change reproduces the source exactly.
    factor = np.where(eligible, (1 - s.discount_cap / 100) / np.clip(1 - disc / 100, 1e-9, None), 1.0)
    net = df["Net_Sales_INR"].to_numpy(float) * factor
    weight = np.where(eligible, 1 - s.volume_loss_pct / 100, 1.0)         # expected orders retained
    keep_p = np.where(df["Is_Returned"], s.return_reduction_pct / 100, 1.0)  # probability order is kept
    cogs = df["COGS"].to_numpy(float) * (1 - s.product_cost_cut_pct / 100)
    deliv = df["Delivery_Cost_INR"].to_numpy(float) * (1 - s.delivery_cost_cut_pct / 100)
    rh = df["Return_Handling_Cost_INR"].to_numpy(float)
    rev = keep_p * net
    profit = rev - cogs - deliv - (1 - keep_p) * rh
    d["Orders"] = weight
    d["Gross"] = df["Gross_Sales_INR"].to_numpy(float) * weight
    d["Net_Sales"] = net * weight
    d["Revenue"] = rev * weight
    d["Profit"] = profit * weight
    d["Returns"] = (1 - keep_p) * weight
    d["Capped"] = eligible
    return d


def scenario_kpis(sd: pd.DataFrame) -> dict:
    orders = sd["Orders"].sum()
    rev = sd["Revenue"].sum()
    return {"orders": orders, "net_sales": sd["Net_Sales"].sum(), "realised_revenue": rev,
            "profit": sd["Profit"].sum(), "margin": sd["Profit"].sum() / rev if rev else np.nan,
            "return_rate": sd["Returns"].sum() / orders if orders else np.nan,
            "discounts": (sd["Gross"] - sd["Net_Sales"]).sum()}


LEVERS = {
    "discount_cap": ("Maximum discount allowed (%)", "lower is the intervention"),
    "return_reduction_pct": ("Returns prevented (%)", "higher is the intervention"),
    "delivery_cost_cut_pct": ("Delivery cost reduction (%)", "higher is the intervention"),
    "product_cost_cut_pct": ("Product cost reduction (%)", "higher is the intervention"),
}


@dataclass
class GoalResult:
    status: str           # "already_met", "found", "unattainable", "not_found"
    value: float | None
    achieved: dict | None
    best: dict | None
    message: str


def goal_seek(df: pd.DataFrame, base: Scenario, lever: str, metric: str, target: float,
              limit: float) -> GoalResult:
    """Find the smallest change in one lever (others held at `base`) that reaches
    the target profit (₹) or margin (fraction). Searches a fine grid up to `limit`."""
    import dataclasses
    if lever == "discount_cap":
        start = base.discount_cap
        grid = np.round(np.arange(start, max(limit, 0) - 1e-9, -0.5), 2)
        if len(grid) == 0 or grid[-1] != limit:
            grid = np.append(grid, limit)
    else:
        start = getattr(base, lever)
        grid = np.round(np.arange(start, limit + 1e-9, 0.5), 2)
        if len(grid) == 0 or grid[-1] != limit:
            grid = np.append(grid, limit)
    vals, res = [], []
    for g in grid:
        k = scenario_kpis(apply_scenario(df, dataclasses.replace(base, **{lever: float(g)})))
        vals.append(k[metric]); res.append(k)
    vals = np.array(vals, float)
    if vals[0] >= target:
        return GoalResult("already_met", float(grid[0]), res[0], res[0],
                          "The current scenario already meets the target; no change to this lever is needed.")
    hit = np.where(vals >= target)[0]
    if len(hit):
        i = int(hit[0])
        return GoalResult("found", float(grid[i]), res[i], res[i], "Target reached.")
    best_i = int(np.nanargmax(vals))
    monotone = bool(np.all(np.diff(vals) >= -1e-6))
    if monotone:
        msg = ("Not achievable with this lever alone within the limit you set: the metric rises steadily as the lever moves, "
               "and even at the limit it stays below target. Combine levers or relax the limit.")
        return GoalResult("unattainable", None, None, res[best_i], msg)
    msg = ("The search did not find a setting that reaches the target. Because the effect is not steady in one direction "
           "(e.g. volume loss offsets price gains), this does not prove the target is impossible.")
    return GoalResult("not_found", None, None, res[best_i], msg)
