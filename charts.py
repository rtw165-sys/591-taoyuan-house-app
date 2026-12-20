"""Matplotlib chart builders for Tkinter embedding with Traditional Chinese support."""

from __future__ import annotations

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("TkAgg")
import matplotlib.pyplot as plt
from matplotlib.figure import Figure

plt.rcParams["font.sans-serif"] = ["Microsoft JhengHei", "Noto Sans TC", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

PALETTE = ["#2563EB", "#0EA5E9", "#10B981", "#F59E0B", "#EF4444", "#8B5CF6", "#EC4899", "#64748B"]

CHART_MODES = [
    "綜合儀表板 (2x2)",
    "行政區行情比較",
    "總價與單價分布",
    "房型與屋齡分析",
    "坪數與總價關係",
]


def _style_ax(ax) -> None:
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.grid(axis="both", linestyle="--", alpha=0.28, color="#94A3B8")


def _empty_figure_message(fig: Figure, msg: str = "目前篩選條件無足夠資料可供繪圖") -> None:
    fig.clear()
    ax = fig.add_subplot(111)
    ax.text(0.5, 0.5, msg, ha="center", va="center", fontsize=13, color="#64748B")
    ax.set_axis_off()


def _plot_region_or_type_bar(ax, df: pd.DataFrame) -> None:
    group_col = "region" if df["region"].nunique() > 1 else "house_type"
    label_name = "行政區" if group_col == "region" else "房型"
    grouped = (
        df.groupby(group_col)["unit_price_wan"]
        .agg(["median", "count"])
        .sort_values("median", ascending=True)
        .tail(15)
    )
    bars = ax.barh(grouped.index, grouped["median"], color="#2563EB", alpha=0.88)
    for bar, (_, row) in zip(bars, grouped.iterrows()):
        ax.text(
            bar.get_width() + 0.4,
            bar.get_y() + bar.get_height() / 2,
            f"{row['median']:.1f}萬 ({int(row['count']):,})",
            va="center",
            fontsize=8.5,
            color="#1E293B",
        )
    ax.set_xlim(0, grouped["median"].max() * 1.24)
    ax.set_title(f"各{label_name}每坪單價中位數", fontsize=11, fontweight="bold", color="#0F172A")
    ax.set_xlabel("單價 (萬/坪)", fontsize=9)
    _style_ax(ax)


def _plot_unit_hist(ax, df: pd.DataFrame) -> None:
    vals = df["unit_price_wan"].dropna()
    ax.hist(vals, bins=32, color="#0EA5E9", edgecolor="white", alpha=0.85)
    mean_v, med_v = vals.mean(), vals.median()
    ax.axvline(mean_v, color="#EF4444", linestyle="--", linewidth=1.6, label=f"平均 {mean_v:.1f} 萬/坪")
    ax.axvline(med_v, color="#10B981", linestyle="-", linewidth=1.8, label=f"中位數 {med_v:.1f} 萬/坪")
    ax.set_title("每坪單價分布", fontsize=11, fontweight="bold", color="#0F172A")
    ax.set_xlabel("單價 (萬/坪)", fontsize=9)
    ax.set_ylabel("物件數", fontsize=9)
    ax.legend(fontsize=8.5, frameon=False)
    _style_ax(ax)


def _plot_type_counts(ax, df: pd.DataFrame) -> None:
    counts = df["house_type"].value_counts().sort_values(ascending=True)
    total = counts.sum()
    bars = ax.barh(counts.index, counts.values, color="#10B981", alpha=0.88)
    for bar, val in zip(bars, counts.values):
        pct = val / total * 100
        ax.text(
            bar.get_width() + max(counts.values) * 0.015,
            bar.get_y() + bar.get_height() / 2,
            f"{val:,} ({pct:.1f}%)",
            va="center",
            fontsize=8.5,
            color="#1E293B",
        )
    ax.set_xlim(0, counts.max() * 1.25)
    ax.set_title("房型物件數量佔比", fontsize=11, fontweight="bold", color="#0F172A")
    ax.set_xlabel("物件數", fontsize=9)
    _style_ax(ax)


def _plot_area_price_scatter(ax, df: pd.DataFrame, fig: Figure | None = None) -> None:
    sample = df.sample(min(len(df), 3000), random_state=42)
    sc = ax.scatter(
        sample["gross_ping"],
        sample["price_wan"],
        c=sample["unit_price_wan"],
        cmap="viridis",
        alpha=0.55,
        s=18,
        edgecolors="none",
    )
    if len(sample) >= 5:
        slope, intercept = np.polyfit(sample["gross_ping"], sample["price_wan"], 1)
        x_line = np.linspace(sample["gross_ping"].min(), sample["gross_ping"].max(), 80)
        ax.plot(x_line, slope * x_line + intercept, color="#EF4444", linewidth=1.6, linestyle="--", label="趨勢線")
        ax.legend(fontsize=8.5, frameon=False)
    if fig is not None:
        cbar = fig.colorbar(sc, ax=ax, pad=0.02)
        cbar.set_label("單價 (萬/坪)", fontsize=8.5)
    ax.set_title(f"權狀坪數 vs 總價 (抽樣 {len(sample):,} 筆)", fontsize=11, fontweight="bold", color="#0F172A")
    ax.set_xlabel("權狀坪數 (坪)", fontsize=9)
    ax.set_ylabel("總價 (萬)", fontsize=9)
    _style_ax(ax)


def render_analytics_chart(fig: Figure, df: pd.DataFrame, mode: str, subtitle: str = "") -> None:
    """Render the selected analytics mode onto the given Matplotlib Figure."""
    if df.empty or len(df) < 2:
        _empty_figure_message(fig)
        return

    fig.clear()
    if mode == "綜合儀表板 (2x2)":
        axes = fig.subplots(2, 2)
        _plot_region_or_type_bar(axes[0, 0], df)
        _plot_unit_hist(axes[0, 1], df)
        _plot_type_counts(axes[1, 0], df)
        _plot_area_price_scatter(axes[1, 1], df, fig=None)
    elif mode == "行政區行情比較":
        ax1, ax2 = fig.subplots(1, 2)
        grouped = (
            df.groupby("region")
            .agg(med_unit=("unit_price_wan", "median"), med_price=("price_wan", "median"), count=("price_wan", "count"))
            .sort_values("med_unit", ascending=True)
        )
        b1 = ax1.barh(grouped.index, grouped["med_unit"], color="#2563EB", alpha=0.88)
        for bar, v in zip(b1, grouped["med_unit"]):
            ax1.text(bar.get_width() + 0.4, bar.get_y() + bar.get_height() / 2, f"{v:.1f}萬", va="center", fontsize=8.5)
        ax1.set_xlim(0, grouped["med_unit"].max() * 1.2)
        ax1.set_title("各行政區每坪單價中位數", fontsize=11, fontweight="bold")
        ax1.set_xlabel("單價 (萬/坪)")
        _style_ax(ax1)

        b2 = ax2.barh(grouped.index, grouped["count"], color="#10B981", alpha=0.88)
        for bar, (cnt, mp) in zip(b2, zip(grouped["count"], grouped["med_price"])):
            ax2.text(
                bar.get_width() + grouped["count"].max() * 0.015,
                bar.get_y() + bar.get_height() / 2,
                f"{int(cnt):,} 筆 | 中位 {mp:,.0f}萬",
                va="center",
                fontsize=8.5,
            )
        ax2.set_xlim(0, grouped["count"].max() * 1.38)
        ax2.set_title("各行政區待售物件數與總價中位數", fontsize=11, fontweight="bold")
        ax2.set_xlabel("物件數")
        _style_ax(ax2)
    elif mode == "總價與單價分布":
        ax1, ax2 = fig.subplots(1, 2)
        p = df["price_wan"].dropna()
        ax1.hist(p, bins=32, color="#6366F1", edgecolor="white", alpha=0.85)
        ax1.axvline(p.median(), color="#10B981", linewidth=1.8, label=f"中位數 {p.median():,.0f} 萬")
        ax1.axvline(p.mean(), color="#EF4444", linestyle="--", linewidth=1.6, label=f"平均 {p.mean():,.0f} 萬")
        ax1.set_title("總價分布", fontsize=11, fontweight="bold")
        ax1.set_xlabel("總價 (萬)")
        ax1.set_ylabel("物件數")
        ax1.legend(fontsize=8.5, frameon=False)
        _style_ax(ax1)
        _plot_unit_hist(ax2, df)
    elif mode == "房型與屋齡分析":
        ax1, ax2 = fig.subplots(1, 2)
        order = df.groupby("house_type")["unit_price_wan"].median().sort_values(ascending=False).index.tolist()
        box_data = [df.loc[df["house_type"] == ht, "unit_price_wan"].dropna().values for ht in order]
        bp = ax1.boxplot(box_data, tick_labels=order, patch_artist=True, showfliers=False)
        for patch, color in zip(bp["boxes"], PALETTE):
            patch.set_facecolor(color)
            patch.set_alpha(0.75)
        ax1.set_title("各房型每坪單價區間 (不含離群值)", fontsize=11, fontweight="bold")
        ax1.set_ylabel("單價 (萬/坪)")
        ax1.tick_params(axis="x", rotation=20)
        _style_ax(ax1)

        aged = df[df["age_years"].notna()].copy()
        if not aged.empty:
            bins = [-0.1, 2, 5, 10, 15, 20, 30, 100]
            labels = ["0-2年", "2-5年", "5-10年", "10-15年", "15-20年", "20-30年", "30年+"]
            aged["age_bin"] = pd.cut(aged["age_years"], bins=bins, labels=labels)
            agg = aged.groupby("age_bin", observed=False)["unit_price_wan"].agg(["median", "count"])
            ax2.plot(agg.index.astype(str), agg["median"], marker="o", color="#F59E0B", linewidth=2.2)
            for idx_i, (x_lbl, row) in enumerate(agg.iterrows()):
                if pd.notna(row["median"]):
                    ax2.text(idx_i, row["median"] + 0.6, f"{row['median']:.1f}\n({int(row['count'])})", ha="center", fontsize=8)
            ax2.set_ylim(0, max(agg["median"].dropna().max() * 1.18, 10))
        ax2.set_title("屋齡區間 vs 每坪單價中位數", fontsize=11, fontweight="bold")
        ax2.set_ylabel("單價 (萬/坪)")
        _style_ax(ax2)
    else:
        ax = fig.add_subplot(111)
        _plot_area_price_scatter(ax, df, fig=fig)

    if subtitle:
        fig.suptitle(subtitle, fontsize=11.5, fontweight="bold", color="#334155")
    fig.tight_layout(rect=[0, 0, 1, 0.96 if subtitle else 1.0])


def render_valuation_hist(fig: Figure, unit_prices: list[float], q25: float, med: float, q75: float, title: str) -> None:
    """Render a compact comparable unit-price distribution chart for seller valuation."""
    fig.clear()
    if not unit_prices:
        _empty_figure_message(fig, "無同區對標案件可繪製分布圖")
        return
    ax = fig.add_subplot(111)
    ax.hist(unit_prices, bins=24, color="#38BDF8", edgecolor="white", alpha=0.82)
    ax.axvspan(q25, q75, color="#10B981", alpha=0.18, label=f"合理區間 P25~P75 ({q25:.1f}~{q75:.1f})")
    ax.axvline(med, color="#059669", linewidth=2.0, label=f"中位數 {med:.1f} 萬/坪")
    ax.set_title(title, fontsize=10.5, fontweight="bold", color="#0F172A")
    ax.set_xlabel("每坪單價 (萬/坪)", fontsize=9)
    ax.set_ylabel("案例數", fontsize=9)
    ax.legend(fontsize=8.5, frameon=False)
    _style_ax(ax)
    fig.tight_layout()
