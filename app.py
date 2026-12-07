"""Profitability Decision Support — Streamlit app.

Upload an order export (CSV) and explore what drives contribution profit,
test what-if scenarios and find the change needed to hit a profit target.
Uploaded data stays in this browser session's memory only.
"""

import dataclasses

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import analytics as A

st.set_page_config(page_title="Profitability Decision Support", page_icon="📊", layout="wide")


def inr(x):
    return A.fmt_inr(x)


def pct(x, d=1):
    return "—" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x:.{d}%}"


# ---------------------------------------------------------------------------
# Upload (session-only, in memory)
# ---------------------------------------------------------------------------
st.sidebar.title("📊 Profitability DSS")
up = st.sidebar.file_uploader("Upload order data (CSV)", type=["csv"],
                              help="Any CSV in the standard order-export format, whatever its filename.")
st.sidebar.caption("⚠️ Public classroom app: do not upload confidential or personal data. "
                   "Files are processed in memory for your session only and are not stored.")

if up is None:
    for k in ("data_key", "df", "report"):
        st.session_state.pop(k, None)
    st.title("Profitability Decision Support")
    st.info("**Upload an order CSV in the sidebar to begin.**\n\n"
            "Sales are strong but profit is disappointing. This tool shows where profit is lost "
            "(discounts, returns, delivery, product mix), lets you test interventions, and finds the change "
            "needed to hit a profit target.")
    with st.expander("Required columns"):
        st.write(", ".join(A.REQUIRED))
        st.caption("Optional (more analysis when present): " + ", ".join(A.OPTIONAL))
    st.stop()

key = (up.name, up.size, getattr(up, "file_id", None))
if st.session_state.get("data_key") != key:
    for k in ("df", "report"):
        st.session_state.pop(k, None)
    try:
        df_all, report = A.prepare(A.load_csv(up.getvalue()))
    except A.DataError as e:
        st.session_state.pop("data_key", None)
        st.error(f"**This file can't be analysed.** {e}")
        st.stop()
    st.session_state.update(data_key=key, df=df_all, report=report)

df_all: pd.DataFrame = st.session_state["df"]
report: A.PrepReport = st.session_state["report"]

# ---------------------------------------------------------------------------
# Filters
# ---------------------------------------------------------------------------
st.sidebar.subheader("Filters")
dmin, dmax = df_all["Order_Date"].min().date(), df_all["Order_Date"].max().date()
dr = st.sidebar.date_input("Order dates", (dmin, dmax), min_value=dmin, max_value=dmax)
sel = {}
for dim in A.DIMENSIONS:
    opts = sorted(df_all[dim].astype(str).unique())
    sel[dim] = st.sidebar.multiselect(dim.replace("_", " "), opts, placeholder="All")

mask = pd.Series(True, index=df_all.index)
if isinstance(dr, (tuple, list)) and len(dr) == 2:
    mask &= df_all["Order_Date"].between(pd.Timestamp(dr[0]), pd.Timestamp(dr[1]))
for dim, vals in sel.items():
    if vals:
        mask &= df_all[dim].astype(str).isin(vals)
df = df_all.loc[mask]

st.title("Profitability Decision Support")
st.caption(f"File: **{up.name}** · {report.rows_out:,} valid orders · {dmin:%d %b %Y} – {dmax:%d %b %Y} "
           f"· showing **{len(df):,}** orders after filters")
if report.notes:
    with st.expander("Data quality notes"):
        for n in report.notes:
            st.write("• " + n)

if df.empty:
    st.warning("No orders match the current filters. Widen the filters in the sidebar.")
    st.stop()

k = A.kpis(df)
tabs = st.tabs(["Overview", "Profit drivers", "Management Insights", "What-if analysis", "Goal seek", "Definitions"])

# ---------------------------------------------------------------------------
# Overview
# ---------------------------------------------------------------------------
with tabs[0]:
    c = st.columns(4)
    c[0].metric("Gross sales", inr(k["gross_sales"]))
    c[1].metric("Realised revenue", inr(k["realised_revenue"]), help="Net sales of orders that were not returned")
    c[2].metric("Contribution profit", inr(k["profit"]))
    c[3].metric("Profit margin", pct(k["margin"]), help="Contribution profit ÷ realised revenue")
    c = st.columns(4)
    c[0].metric("Orders", f"{k['orders']:,}")
    c[1].metric("Return rate", pct(k["return_rate"]))
    c[2].metric("Late deliveries", pct(k.get("late_rate")))
    c[3].metric("Avg customer rating", f"{k['rating']:.2f} ★" if "rating" in k else "—")

    st.subheader("From gross sales to contribution profit")
    steps = [("Gross sales", k["gross_sales"]), ("Discounts", -k["discounts"]), ("Refunded returns", -k["refunds"]),
             ("Product cost", -k["cogs"]), ("Delivery cost", -k["delivery"]), ("Return handling", -k["return_handling"])]
    fig = go.Figure(go.Waterfall(
        x=[s[0] for s in steps] + ["Contribution profit"], y=[s[1] for s in steps] + [0],
        measure=["absolute"] + ["relative"] * 5 + ["total"],
        text=[inr(s[1]) for s in steps] + [inr(k["profit"])], textposition="outside",
        decreasing={"marker": {"color": "#d9534f"}}, increasing={"marker": {"color": "#5cb85c"}},
        totals={"marker": {"color": "#2c7be5"}}))
    fig.update_layout(height=420, margin=dict(t=20, b=20), yaxis_title="₹")
    st.plotly_chart(fig, width="stretch")
    st.caption("Product cost includes goods that were returned, which are treated as written off "
               "(this is how the source data's profit figure is calculated).")

    st.subheader("Daily trend")
    daily = df.groupby("Order_Date").agg(Net_Sales=("Net_Sales_INR", "sum"), Revenue=("Realised_Revenue", "sum"),
                                         Profit=("Profit", "sum")).reset_index()
    daily["Margin"] = daily["Profit"] / daily["Revenue"].replace(0, np.nan)
    f2 = go.Figure()
    f2.add_bar(x=daily["Order_Date"], y=daily["Net_Sales"], name="Net sales", marker_color="#a6c8f0")
    f2.add_bar(x=daily["Order_Date"], y=daily["Profit"], name="Contribution profit", marker_color="#2c7be5")
    f2.add_scatter(x=daily["Order_Date"], y=daily["Margin"], name="Margin", yaxis="y2", mode="lines+markers",
                   line=dict(color="#e67e22"))
    f2.update_layout(barmode="overlay", height=380, margin=dict(t=20, b=20),
                     yaxis=dict(title="₹"), yaxis2=dict(title="Margin", overlaying="y", side="right", tickformat=".0%"),
                     legend=dict(orientation="h", y=1.1))
    st.plotly_chart(f2, width="stretch")

# ---------------------------------------------------------------------------
# Drivers
# ---------------------------------------------------------------------------
with tabs[1]:
    dim = st.radio("Break down by", ["Discount_Band"] + A.DIMENSIONS, horizontal=True,
                   format_func=lambda s: s.replace("_", " "))
    t = A.segment_table(df, dim).reset_index()
    t[dim] = t[dim].astype(str)
    left, right = st.columns(2)
    with left:
        fig = px.bar(t, x=dim, y="Profit", color="Margin", color_continuous_scale="RdYlGn",
                     title="Contribution profit (colour = margin)", text=t["Margin"].map(lambda v: pct(v, 0)))
        fig.update_layout(height=400, coloraxis_colorbar_tickformat=".0%")
        st.plotly_chart(fig, width="stretch")
    with right:
        fig = px.scatter(t, x="Avg_Discount_Pct", y="Return_Rate", size="Orders", color="Margin",
                         color_continuous_scale="RdYlGn", hover_name=dim, text=dim,
                         title="Discount vs return rate (bubble = orders)")
        fig.update_traces(textposition="top center")
        fig.update_layout(height=400, yaxis_tickformat=".0%", coloraxis_colorbar_tickformat=".0%")
        st.plotly_chart(fig, width="stretch")
    show = t.copy()
    fmt = {"Net_Sales": inr, "Revenue": inr, "Profit": inr, "Margin": pct, "Return_Rate": pct,
           "Profit_Share": pct, "Late_Rate": pct, "Avg_Discount_Pct": lambda v: f"{v:.1f}%",
           "Avg_Rating": lambda v: "—" if pd.isna(v) else f"{v:.2f}"}
    for col, f in fmt.items():
        if col in show:
            show[col] = show[col].map(f)
    st.dataframe(show, width="stretch", hide_index=True)

    if "Return_Reason" in df and df["Is_Returned"].any():
        c1, c2 = st.columns(2)
        with c1:
            rr = df[df["Is_Returned"] & (df["Return_Reason"] != "")]
            rr = rr.groupby("Return_Reason").agg(Returns=("Order_ID", "size"),
                                                  Profit_lost=("Profit", lambda s: -s.sum())).reset_index()
            fig = px.bar(rr.sort_values("Returns"), x="Returns", y="Return_Reason", orientation="h",
                         title="Why orders come back", hover_data={"Profit_lost": ":,.0f"})
            fig.update_layout(height=360)
            st.plotly_chart(fig, width="stretch")
        with c2:
            if "Is_Late" in df and "Customer_Rating" in df:
                dd = df.dropna(subset=["Is_Late"]).copy()
                dd["Delivery"] = np.where(dd["Is_Late"] == 1, "Late", "On time")
                g = dd.groupby("Delivery").agg(Rating=("Customer_Rating", "mean"),
                                               Return_rate=("Is_Returned", "mean")).reset_index()
                fig = px.bar(g, x="Delivery", y="Rating", text=g["Rating"].round(2),
                             title="Customer rating: late vs on-time delivery")
                fig.update_layout(height=360, yaxis_range=[0, 5])
                st.plotly_chart(fig, width="stretch")

# ---------------------------------------------------------------------------
# Insights
# ---------------------------------------------------------------------------
with tabs[2]:
    st.subheader("Management Insights")
    st.caption("Generated from the data currently selected; they update with the filters.")
    for line in A.insights(df):
        st.markdown("- " + line)

# ---------------------------------------------------------------------------
# What-if
# ---------------------------------------------------------------------------
def scenario_inputs(prefix: str) -> A.Scenario:
    camps = sorted(df["Campaign"].astype(str).unique())
    c1, c2 = st.columns(2)
    with c1:
        cap = st.slider("Maximum discount allowed (%)", 0, 100, 100, 1, key=prefix + "cap",
                        help="Orders with a deeper discount are repriced at this cap. 100 = no change.")
        cap_c = st.multiselect("Apply the cap to campaigns", camps, key=prefix + "camps", placeholder="All campaigns")
        vol = st.slider("Capped orders assumed lost (%)", 0, 100, 0, 1, key=prefix + "vol",
                        help="Some customers may not buy at a smaller discount. 0 = assume none are lost.")
    with c2:
        ret = st.slider("Returns prevented (%)", 0, 100, 0, 1, key=prefix + "ret",
                        help="Share of today's returns kept, e.g. via better size guides or faster delivery.")
        dl = st.slider("Delivery cost reduction (%)", 0, 50, 0, 1, key=prefix + "dl")
        pc = st.slider("Product cost reduction (%)", 0, 30, 0, 1, key=prefix + "pc")
    return A.Scenario(discount_cap=float(cap), cap_campaigns=tuple(cap_c), volume_loss_pct=float(vol),
                      return_reduction_pct=float(ret), delivery_cost_cut_pct=float(dl), product_cost_cut_pct=float(pc))


with tabs[3]:
    st.subheader("What-if analysis")
    st.caption("Applies to the orders currently selected by the filters. Results are hypothetical estimates, "
               "not forecasts: each lever is applied to the same historical orders, with everything else held constant.")
    s = scenario_inputs("wi_")
    base = A.scenario_kpis(A.apply_scenario(df, A.Scenario()))
    new = A.scenario_kpis(A.apply_scenario(df, s))

    rows = [("Orders (expected)", "orders", lambda v: f"{v:,.0f}"), ("Discounts given", "discounts", inr),
            ("Realised revenue", "realised_revenue", inr), ("Contribution profit", "profit", inr),
            ("Profit margin", "margin", pct), ("Return rate", "return_rate", pct)]
    tbl = pd.DataFrame([{"Measure": n, "Historical (actual)": f(base[key]), "Scenario (estimate)": f(new[key]),
                         "Change": (pct(new[key] - base[key]).replace("%", " pp") if key in ("margin", "return_rate")
                                    else (inr(new[key] - base[key]) if key != "orders" else f"{new[key] - base[key]:+,.0f}"))}
                        for n, key, f in rows])
    c1, c2, c3 = st.columns(3)
    c1.metric("Contribution profit", inr(new["profit"]), inr(new["profit"] - base["profit"]))
    c2.metric("Profit margin", pct(new["margin"]), f"{(new['margin'] - base['margin']) * 100:+.1f} pp")
    c3.metric("Return rate", pct(new["return_rate"]), f"{(new['return_rate'] - base['return_rate']) * 100:+.1f} pp",
              delta_color="inverse")
    st.dataframe(tbl, width="stretch", hide_index=True)

    # Contribution of each lever, and the interaction between them
    if not s.is_baseline():
        st.markdown("**Which lever contributes what**")
        parts = []
        singles = {
            "Discount cap" + (" (incl. volume loss)" if s.volume_loss_pct else ""):
                A.Scenario(discount_cap=s.discount_cap, cap_campaigns=s.cap_campaigns, volume_loss_pct=s.volume_loss_pct),
            "Fewer returns": A.Scenario(return_reduction_pct=s.return_reduction_pct),
            "Cheaper delivery": A.Scenario(delivery_cost_cut_pct=s.delivery_cost_cut_pct),
            "Cheaper product": A.Scenario(product_cost_cut_pct=s.product_cost_cut_pct),
        }
        for name, sc in singles.items():
            if not sc.is_baseline():
                parts.append((name, A.scenario_kpis(A.apply_scenario(df, sc))["profit"] - base["profit"]))
        total = new["profit"] - base["profit"]
        inter = total - sum(p[1] for p in parts)
        if abs(inter) > 1:
            parts.append(("Interaction between levers", inter))
        fig = go.Figure(go.Waterfall(x=[p[0] for p in parts] + ["Total change"], y=[p[1] for p in parts] + [0],
                                     measure=["relative"] * len(parts) + ["total"],
                                     text=[inr(p[1]) for p in parts] + [inr(total)], textposition="outside"))
        fig.update_layout(height=360, margin=dict(t=20, b=20), yaxis_title="₹ change in profit")
        st.plotly_chart(fig, width="stretch")
        st.caption("Each bar is the lever on its own. 'Interaction' corrects for overlap — e.g. a prevented return on an "
                   "order whose price was also changed — so the total is not double-counted.")

    with st.expander("Assumptions behind these estimates"):
        st.markdown(
            "- **Discount cap:** orders discounted above the cap are repriced at the cap; product and delivery cost unchanged. "
            "Unless you set a volume loss, demand is assumed unchanged — in reality, fewer customers may buy.\n"
            "- **Returns prevented:** that share of each returned order is treated as kept (revenue earned, no return-handling cost). "
            "Product cost was already incurred either way.\n"
            "- **Cost reductions** apply uniformly to every selected order.\n"
            "- Levers are applied together to each order, so overlaps are counted once.\n"
            "- Historical patterns (e.g. deep discounts having more returns) are associations; the scenario does "
            "**not** assume that changing one lever automatically changes another.")

# ---------------------------------------------------------------------------
# Goal seek
# ---------------------------------------------------------------------------
with tabs[4]:
    st.subheader("Goal seek: what would it take?")
    st.caption("Pick a target and one lever to adjust. Other levers are held at the values set on the What-if tab.")
    base_s = dataclasses.replace(s)
    cur = A.scenario_kpis(A.apply_scenario(df, base_s))
    c1, c2, c3 = st.columns(3)
    with c1:
        metric = st.radio("Target", ["margin", "profit"], format_func=lambda m: "Profit margin" if m == "margin" else "Contribution profit (₹)")
    with c2:
        if metric == "margin":
            target = st.number_input("Target margin (%)", -100.0, 99.0,
                                     float(round(max(cur["margin"] * 100 + 5, 0), 1)), 0.5) / 100
        else:
            target = st.number_input("Target profit (₹)", value=float(round(cur["profit"] * 1.2, -3)), step=100000.0)
    with c3:
        lever = st.selectbox("Lever to adjust", list(A.LEVERS), format_func=lambda l: A.LEVERS[l][0])
    cur_val = float(getattr(base_s, lever))
    if lever == "discount_cap":
        lo_, hi_, default, lbl = 0, int(cur_val), 0, "Lowest discount cap management will accept (%)"
    else:
        hi_ = {"return_reduction_pct": 100, "delivery_cost_cut_pct": 50, "product_cost_cut_pct": 30}[lever]
        lo_, default, lbl = int(cur_val), max(int(cur_val), hi_ // 2), "Maximum feasible change (%)"
    if hi_ > lo_:
        limit = st.slider(lbl, lo_, hi_, default, 1)
    else:
        limit = cur_val
        st.info("This lever is already at its limit on the What-if tab; choose another lever or reset it there.")
    st.write(f"Current scenario: profit **{inr(cur['profit'])}**, margin **{pct(cur['margin'])}**.")
    res = A.goal_seek(df, base_s, lever, metric, target, float(limit))
    label = A.LEVERS[lever][0]
    if res.status == "already_met":
        st.success(res.message)
    elif res.status == "found":
        st.success(f"**{label}: {res.value:g}%** reaches the target — estimated profit {inr(res.achieved['profit'])}, "
                   f"margin {pct(res.achieved['margin'])}.")
    elif res.status == "unattainable":
        st.error(f"{res.message} Best within the limit: profit {inr(res.best['profit'])}, margin {pct(res.best['margin'])}.")
    else:
        st.warning(f"{res.message} Best found: profit {inr(res.best['profit'])}, margin {pct(res.best['margin'])}.")
    st.caption("Method: tries the lever in 0.5-point steps from its current value up to your limit and reports the smallest "
               "change that meets the target. Estimates rest on the What-if assumptions and are not guaranteed outcomes.")

# ---------------------------------------------------------------------------
# Definitions
# ---------------------------------------------------------------------------
with tabs[5]:
    st.subheader("How the numbers are calculated")
    st.markdown(
        "| Measure | Calculation |\n|---|---|\n"
        "| Gross sales | List price × units |\n"
        "| Discounts | Gross sales − net sales |\n"
        "| Net sales | Price actually charged, after discount (all orders) |\n"
        "| Refunded returns | Net sales of returned orders |\n"
        "| **Realised revenue** | Net sales of orders that were **not** returned |\n"
        "| Product cost | Unit cost × units, for all orders (returned goods treated as written off) |\n"
        "| Delivery cost | Charged on every order |\n"
        "| Return handling | Charged on returned orders |\n"
        "| **Contribution profit** | Realised revenue − product cost − delivery cost − return handling |\n"
        "| **Profit margin** | Contribution profit ÷ realised revenue |\n"
        "| Return rate | Returned orders ÷ all orders |\n"
        "| Late delivery | Actual delivery hours > promised hours |\n")
    if report.profit_check_max_diff is not None:
        st.success(f"Reconciliation: the recomputed profit matches the file's Contribution_Profit_INR column "
                   f"(largest row difference ₹{report.profit_check_max_diff:,.2f}).")
