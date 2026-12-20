"""Tkinter standalone desktop app for Taoyuan house buying, selling valuation, and analytics."""

from __future__ import annotations

import ctypes
import io
import math
import threading
import tkinter as tk
import urllib.request
import webbrowser
from tkinter import filedialog, messagebox, ttk
from typing import Any

from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from matplotlib.figure import Figure
from PIL import Image, ImageTk

from charts import CHART_MODES, render_analytics_chart, render_valuation_hist
from db_service import HouseDatabaseService

PAGE_SIZE = 100

SORT_LABEL_TO_COL = {
    "總價": "price_wan",
    "每坪單價": "unit_price_wan",
    "權狀坪數": "gross_ping",
    "屋齡": "age_years",
    "房數": "rooms",
    "行政區": "region",
}
COL_TO_SORT_LABEL = {v: k for k, v in SORT_LABEL_TO_COL.items()}


def _enable_high_dpi() -> None:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass


def _parse_float_or_none(val: str) -> float | None:
    s = val.strip()
    if not s:
        return None
    return float(s)


def _calc_monthly_mortgage(price_wan: float, loan_ratio: float, years: int, annual_rate_pct: float) -> tuple[float, float]:
    """Return (down_payment_wan, monthly_payment_ntd)."""
    loan_wan = price_wan * (loan_ratio / 100.0)
    down_wan = price_wan - loan_wan
    principal = loan_wan * 10000.0
    months = max(1, years * 12)
    monthly_rate = (annual_rate_pct / 100.0) / 12.0
    if monthly_rate <= 0:
        return down_wan, principal / months
    factor = (1 + monthly_rate) ** months
    monthly = principal * (monthly_rate * factor) / (factor - 1)
    return down_wan, monthly


class HouseApp(tk.Tk):
    """Main desktop application window."""

    def __init__(self, db_service: HouseDatabaseService | None = None) -> None:
        super().__init__()
        self.db = db_service or HouseDatabaseService()

        self.title("桃園買賣屋智慧查詢與行情分析系統 (Tkinter 單機版)")
        self.geometry("1420x880")
        self.minsize(1180, 740)
        self.configure(bg="#F1F5F9")

        self.options = self.db.get_filter_options()
        self.current_page = 1
        self.total_pages = 1
        self.current_rows: dict[str, dict[str, Any]] = {}
        self.selected_house: dict[str, Any] | None = None
        self.compare_items: dict[str, dict[str, Any]] = {}
        self.current_photo: ImageTk.PhotoImage | None = None
        self._img_request_id = 0
        self.editing_user_house_id: str | None = None

        self._setup_styles()
        self._build_header()
        self._build_notebook()
        self._refresh_header_stats()
        self.run_search(reset_page=True)
        self.refresh_analytics()
        self.refresh_favorites_tab()
        self.refresh_user_listings_table()

    # ------------------------------------------------------------------ Styling
    def _setup_styles(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")

        base_font = ("Microsoft JhengHei UI", 10)
        bold_font = ("Microsoft JhengHei UI", 10, "bold")
        self.option_add("*Font", base_font)

        style.configure("TFrame", background="#F1F5F9")
        style.configure("Card.TFrame", background="#FFFFFF", relief="flat")
        style.configure("TLabel", background="#F1F5F9", foreground="#1E293B")
        style.configure("Card.TLabel", background="#FFFFFF", foreground="#1E293B")
        style.configure("Muted.TLabel", background="#FFFFFF", foreground="#64748B", font=("Microsoft JhengHei UI", 9))
        style.configure("SectionTitle.TLabel", background="#FFFFFF", foreground="#0F172A", font=("Microsoft JhengHei UI", 11, "bold"))
        style.configure("KpiValue.TLabel", background="#FFFFFF", foreground="#1D4ED8", font=("Microsoft JhengHei UI", 13, "bold"))
        style.configure("KpiLabel.TLabel", background="#FFFFFF", foreground="#64748B", font=("Microsoft JhengHei UI", 9))

        style.configure("TNotebook", background="#F1F5F9", borderwidth=0)
        style.configure("TNotebook.Tab", padding=(16, 8), font=bold_font, background="#E2E8F0", foreground="#334155")
        style.map("TNotebook.Tab", background=[("selected", "#FFFFFF")], foreground=[("selected", "#1D4ED8")])

        style.configure("Primary.TButton", font=bold_font, background="#2563EB", foreground="#FFFFFF", padding=(12, 6))
        style.map("Primary.TButton", background=[("active", "#1D4ED8")])
        style.configure("Secondary.TButton", font=base_font, background="#E2E8F0", foreground="#1E293B", padding=(10, 6))
        style.map("Secondary.TButton", background=[("active", "#CBD5E1")])
        style.configure("Danger.TButton", font=base_font, background="#FEE2E2", foreground="#B91C1C", padding=(10, 6))
        style.map("Danger.TButton", background=[("active", "#FECACA")])

        style.configure("Treeview", background="#FFFFFF", fieldbackground="#FFFFFF", foreground="#0F172A", rowheight=27, font=("Microsoft JhengHei UI", 9))
        style.configure("Treeview.Heading", background="#E2E8F0", foreground="#0F172A", font=("Microsoft JhengHei UI", 9, "bold"), padding=(6, 5))
        style.map("Treeview", background=[("selected", "#DBEAFE")], foreground=[("selected", "#1E3A8A")])

    # ------------------------------------------------------------------ Header
    def _build_header(self) -> None:
        header = tk.Frame(self, bg="#0F172A", height=56)
        header.pack(fill="x", side="top")
        header.pack_propagate(False)

        tk.Label(
            header,
            text="桃園買賣屋智慧查詢與行情分析系統",
            bg="#0F172A",
            fg="#FFFFFF",
            font=("Microsoft JhengHei UI", 14, "bold"),
        ).pack(side="left", padx=18)

        self.header_badge_var = tk.StringVar(value="載入中...")
        tk.Label(
            header,
            textvariable=self.header_badge_var,
            bg="#1E293B",
            fg="#93C5FD",
            font=("Microsoft JhengHei UI", 9, "bold"),
            padx=12,
            pady=4,
        ).pack(side="left", padx=8)

        btn_frame = tk.Frame(header, bg="#0F172A")
        btn_frame.pack(side="right", padx=14)

        tk.Button(
            btn_frame,
            text="匯出查詢 CSV",
            command=self.export_current_csv,
            bg="#1E293B",
            fg="#E2E8F0",
            activebackground="#334155",
            activeforeground="#FFFFFF",
            relief="flat",
            padx=12,
            pady=5,
            cursor="hand2",
        ).pack(side="left", padx=5)

        self.rebuild_btn = tk.Button(
            btn_frame,
            text="重新同步清理資料庫",
            command=self.rebuild_database_async,
            bg="#2563EB",
            fg="#FFFFFF",
            activebackground="#1D4ED8",
            activeforeground="#FFFFFF",
            relief="flat",
            padx=12,
            pady=5,
            cursor="hand2",
        )
        self.rebuild_btn.pack(side="left", padx=5)

    def _refresh_header_stats(self) -> None:
        stats = self.db.get_overview_stats()
        self.header_badge_var.set(
            f"有效物件 {stats['total_count']:,} 筆  |  自建刊登 {stats['user_count'] or 0} 筆  |  收藏 {stats['fav_count']} 筆"
        )

    def rebuild_database_async(self) -> None:
        self.rebuild_btn.config(state="disabled", text="同步清理中...")

        def worker() -> None:
            result = self.db.rebuild_clean_table()
            self.after(0, lambda: self._on_rebuild_done(result))

        threading.Thread(target=worker, daemon=True).start()

    def _on_rebuild_done(self, result: dict[str, int]) -> None:
        self.rebuild_btn.config(state="normal", text="重新同步清理資料庫")
        self.options = self.db.get_filter_options()
        self._refresh_header_stats()
        self.run_search(reset_page=True)
        self.refresh_analytics()
        messagebox.showinfo(
            "資料庫同步完成",
            f"原始筆數：{result['raw_count']:,}\n"
            f"清理去重後：{result['clean_count']:,} 筆\n"
            f"自建刊登：{result['user_count']} 筆",
        )

    # ------------------------------------------------------------------ Notebook
    def _build_notebook(self) -> None:
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=10, pady=10)

        self.tab_search = ttk.Frame(self.notebook)
        self.tab_sell = ttk.Frame(self.notebook)
        self.tab_charts = ttk.Frame(self.notebook)
        self.tab_favs = ttk.Frame(self.notebook)

        self.notebook.add(self.tab_search, text="  買房智慧查詢  ")
        self.notebook.add(self.tab_sell, text="  賣房估價與刊登  ")
        self.notebook.add(self.tab_charts, text="  數據視覺化儀表板  ")
        self.notebook.add(self.tab_favs, text="  我的收藏與物件比較  ")

        self._build_search_tab()
        self._build_sell_tab()
        self._build_charts_tab()
        self._build_favorites_tab()

    # ================================================================== Tab 1: Search
    def _build_search_tab(self) -> None:
        # Filter Card
        filter_card = ttk.Frame(self.tab_search, style="Card.TFrame", padding=12)
        filter_card.pack(fill="x", padx=4, pady=(4, 8))

        self.var_keyword = tk.StringVar()
        self.var_region = tk.StringVar(value="全部")
        self.var_type = tk.StringVar(value="全部")
        self.var_rooms = tk.StringVar(value="不限")
        self.var_source = tk.StringVar(value="全部")
        self.var_min_price = tk.StringVar()
        self.var_max_price = tk.StringVar()
        self.var_min_unit = tk.StringVar()
        self.var_max_unit = tk.StringVar()
        self.var_min_ping = tk.StringVar()
        self.var_max_ping = tk.StringVar()
        self.var_max_age = tk.StringVar()
        self.var_fav_only = tk.BooleanVar(value=False)
        self.var_sort_label = tk.StringVar(value="總價")
        self.var_sort_dir = tk.StringVar(value="由低到高")

        # Row 1: Keyword, Region, Type, Rooms, Source
        r1 = ttk.Frame(filter_card, style="Card.TFrame")
        r1.pack(fill="x", pady=(0, 8))

        self._labeled_entry(r1, "關鍵字 (標題/路名)", self.var_keyword, width=24, on_enter=lambda: self.run_search(True))
        self._labeled_combo(r1, "行政區", self.var_region, ["全部"] + self.options["regions"], width=11)
        self._labeled_combo(r1, "房型", self.var_type, ["全部"] + self.options["house_types"], width=11)
        self._labeled_combo(r1, "房數", self.var_rooms, ["不限", "1房", "2房", "3房", "4房以上"], width=9)
        self._labeled_combo(r1, "資料來源", self.var_source, ["全部", "僅591", "自建刊登"], width=10)
        self._labeled_combo(r1, "排序欄位", self.var_sort_label, list(SORT_LABEL_TO_COL.keys()), width=10)
        self._labeled_combo(r1, "方向", self.var_sort_dir, ["由低到高", "由高到低"], width=9)

        # Row 2: Numeric ranges + action buttons
        r2 = ttk.Frame(filter_card, style="Card.TFrame")
        r2.pack(fill="x")

        self._range_entries(r2, "總價 (萬)", self.var_min_price, self.var_max_price)
        self._range_entries(r2, "單價 (萬/坪)", self.var_min_unit, self.var_max_unit)
        self._range_entries(r2, "權狀 (坪)", self.var_min_ping, self.var_max_ping)
        self._labeled_entry(r2, "屋齡上限 (年)", self.var_max_age, width=7, on_enter=lambda: self.run_search(True))

        chk = ttk.Checkbutton(r2, text="僅看收藏", variable=self.var_fav_only, command=lambda: self.run_search(True))
        chk.pack(side="left", padx=(8, 12), pady=(14, 0))

        ttk.Button(r2, text="重設條件", style="Secondary.TButton", command=self.reset_filters).pack(side="right", padx=4, pady=(10, 0))
        ttk.Button(r2, text="立即查詢", style="Primary.TButton", command=lambda: self.run_search(True)).pack(side="right", padx=4, pady=(10, 0))

        # Main split: Left KPI+Table+Pager | Right Detail+Mortgage
        body = ttk.PanedWindow(self.tab_search, orient="horizontal")
        body.pack(fill="both", expand=True, padx=4, pady=2)

        left_pane = ttk.Frame(body)
        right_pane = ttk.Frame(body, width=380)
        body.add(left_pane, weight=3)
        body.add(right_pane, weight=1)

        # KPI Strip
        kpi_frame = ttk.Frame(left_pane, style="Card.TFrame", padding=(12, 8))
        kpi_frame.pack(fill="x", pady=(0, 6))
        self.kpi_count = self._kpi_box(kpi_frame, "符合筆數", "-")
        self.kpi_avg_price = self._kpi_box(kpi_frame, "平均總價", "-")
        self.kpi_med_unit = self._kpi_box(kpi_frame, "每坪單價中位數", "-")
        self.kpi_avg_ping = self._kpi_box(kpi_frame, "平均權狀坪數", "-")

        # Treeview Table
        table_card = ttk.Frame(left_pane, style="Card.TFrame", padding=6)
        table_card.pack(fill="both", expand=True)

        cols = ("fav", "region", "title", "price_wan", "unit_price_wan", "house_type", "layout", "gross_ping", "age_years", "floor_text", "source")
        self.tree_search = ttk.Treeview(table_card, columns=cols, show="headings", selectmode="browse")
        col_cfg = [
            ("fav", "★", 36, "center"),
            ("region", "區域", 72, "center"),
            ("title", "物件標題", 310, "w"),
            ("price_wan", "總價(萬)", 84, "e"),
            ("unit_price_wan", "單價(萬/坪)", 88, "e"),
            ("house_type", "房型", 80, "center"),
            ("layout", "格局", 92, "center"),
            ("gross_ping", "權狀(坪)", 78, "e"),
            ("age_years", "屋齡(年)", 72, "e"),
            ("floor_text", "樓層", 76, "center"),
            ("source", "來源", 56, "center"),
        ]
        for cid, heading, width, anchor in col_cfg:
            self.tree_search.heading(cid, text=heading, command=lambda c=cid: self._on_tree_heading_click(c))
            self.tree_search.column(cid, width=width, minwidth=36, anchor=anchor)

        self.tree_search.tag_configure("odd", background="#F8FAFC")
        self.tree_search.tag_configure("even", background="#FFFFFF")
        self.tree_search.tag_configure("user_src", foreground="#047857")

        vsb = ttk.Scrollbar(table_card, orient="vertical", command=self.tree_search.yview)
        hsb = ttk.Scrollbar(table_card, orient="horizontal", command=self.tree_search.xview)
        self.tree_search.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.tree_search.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        table_card.rowconfigure(0, weight=1)
        table_card.columnconfigure(0, weight=1)

        self.tree_search.bind("<<TreeviewSelect>>", self._on_search_select)
        self.tree_search.bind("<Double-1>", lambda _e: self._open_selected_link())

        # Pagination bar
        pager = ttk.Frame(left_pane, style="Card.TFrame", padding=(10, 6))
        pager.pack(fill="x", pady=(6, 0))
        self.page_info_var = tk.StringVar(value="第 1 / 1 頁")
        ttk.Button(pager, text="|< 第一頁", style="Secondary.TButton", command=lambda: self._go_page(1)).pack(side="left", padx=2)
        ttk.Button(pager, text="< 上一頁", style="Secondary.TButton", command=lambda: self._go_page(self.current_page - 1)).pack(side="left", padx=2)
        ttk.Label(pager, textvariable=self.page_info_var, style="Card.TLabel").pack(side="left", padx=14)
        ttk.Button(pager, text="下一頁 >", style="Secondary.TButton", command=lambda: self._go_page(self.current_page + 1)).pack(side="left", padx=2)
        ttk.Button(pager, text="最後一頁 >|", style="Secondary.TButton", command=lambda: self._go_page(self.total_pages)).pack(side="left", padx=2)

        # Right Detail + Mortgage Card
        detail_card = ttk.Frame(right_pane, style="Card.TFrame", padding=12)
        detail_card.pack(fill="both", expand=True)

        ttk.Label(detail_card, text="物件詳情與試算", style="SectionTitle.TLabel").pack(anchor="w")

        self.img_label = tk.Label(
            detail_card,
            text="點選左側物件即可檢視照片與詳情",
            bg="#F1F5F9",
            fg="#64748B",
            height=10,
            relief="flat",
        )
        self.img_label.pack(fill="x", pady=(8, 8))

        self.detail_title_var = tk.StringVar(value="尚未選取物件")
        tk.Label(
            detail_card,
            textvariable=self.detail_title_var,
            bg="#FFFFFF",
            fg="#0F172A",
            font=("Microsoft JhengHei UI", 10, "bold"),
            wraplength=340,
            justify="left",
        ).pack(anchor="w", pady=(0, 6))

        self.detail_info_var = tk.StringVar(value="點選列表任一列，即可查看價格拆解、坪數公設比與房貸試算。")
        tk.Label(
            detail_card,
            textvariable=self.detail_info_var,
            bg="#FFFFFF",
            fg="#334155",
            font=("Microsoft JhengHei UI", 9),
            wraplength=340,
            justify="left",
        ).pack(anchor="w", pady=(0, 10))

        act_row = ttk.Frame(detail_card, style="Card.TFrame")
        act_row.pack(fill="x", pady=(0, 10))
        self.btn_fav = ttk.Button(act_row, text="★ 加入收藏", style="Secondary.TButton", command=self._toggle_selected_favorite)
        self.btn_fav.pack(side="left", padx=(0, 6))
        ttk.Button(act_row, text="加入比較", style="Secondary.TButton", command=self._add_selected_compare).pack(side="left", padx=(0, 6))
        ttk.Button(act_row, text="開啟 591 連結", style="Primary.TButton", command=self._open_selected_link).pack(side="left")

        # Mortgage calculator
        ttk.Separator(detail_card, orient="horizontal").pack(fill="x", pady=8)
        ttk.Label(detail_card, text="房貸試算器 (本息平均攤還)", style="SectionTitle.TLabel").pack(anchor="w", pady=(0, 6))

        m_grid = ttk.Frame(detail_card, style="Card.TFrame")
        m_grid.pack(fill="x")
        self.var_loan_ratio = tk.StringVar(value="80")
        self.var_loan_years = tk.StringVar(value="30")
        self.var_loan_rate = tk.StringVar(value="2.2")

        ttk.Label(m_grid, text="貸款成數(%)", style="Card.TLabel").grid(row=0, column=0, sticky="w", pady=2)
        ttk.Entry(m_grid, textvariable=self.var_loan_ratio, width=8).grid(row=0, column=1, padx=6, pady=2)
        ttk.Label(m_grid, text="年限", style="Card.TLabel").grid(row=0, column=2, sticky="w", pady=2)
        ttk.Entry(m_grid, textvariable=self.var_loan_years, width=6).grid(row=0, column=3, padx=6, pady=2)
        ttk.Label(m_grid, text="年利率(%)", style="Card.TLabel").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Entry(m_grid, textvariable=self.var_loan_rate, width=8).grid(row=1, column=1, padx=6, pady=4)
        ttk.Button(m_grid, text="試算", style="Secondary.TButton", command=self._update_mortgage_display).grid(row=1, column=2, columnspan=2, sticky="ew", padx=6)

        self.mortgage_result_var = tk.StringVar(value="選取物件後自動顯示自備款與月付金")
        tk.Label(
            detail_card,
            textvariable=self.mortgage_result_var,
            bg="#EFF6FF",
            fg="#1E40AF",
            font=("Microsoft JhengHei UI", 9, "bold"),
            padx=10,
            pady=8,
            justify="left",
            wraplength=330,
        ).pack(fill="x", pady=(8, 0))

    def _labeled_entry(self, parent, label: str, var: tk.StringVar, width: int = 12, on_enter=None) -> None:
        box = ttk.Frame(parent, style="Card.TFrame")
        box.pack(side="left", padx=(0, 10))
        ttk.Label(box, text=label, style="Muted.TLabel").pack(anchor="w")
        ent = ttk.Entry(box, textvariable=var, width=width)
        ent.pack(anchor="w", pady=(2, 0))
        if on_enter:
            ent.bind("<Return>", lambda _e: on_enter())

    def _labeled_combo(self, parent, label: str, var: tk.StringVar, values: list[str], width: int = 12) -> None:
        box = ttk.Frame(parent, style="Card.TFrame")
        box.pack(side="left", padx=(0, 10))
        ttk.Label(box, text=label, style="Muted.TLabel").pack(anchor="w")
        cb = ttk.Combobox(box, textvariable=var, values=values, width=width, state="readonly")
        cb.pack(anchor="w", pady=(2, 0))

    def _range_entries(self, parent, label: str, min_var: tk.StringVar, max_var: tk.StringVar) -> None:
        box = ttk.Frame(parent, style="Card.TFrame")
        box.pack(side="left", padx=(0, 12))
        ttk.Label(box, text=label, style="Muted.TLabel").pack(anchor="w")
        row = ttk.Frame(box, style="Card.TFrame")
        row.pack(anchor="w", pady=(2, 0))
        e1 = ttk.Entry(row, textvariable=min_var, width=7)
        e1.pack(side="left")
        ttk.Label(row, text="~", style="Card.TLabel").pack(side="left", padx=3)
        e2 = ttk.Entry(row, textvariable=max_var, width=7)
        e2.pack(side="left")
        e1.bind("<Return>", lambda _e: self.run_search(True))
        e2.bind("<Return>", lambda _e: self.run_search(True))

    def _kpi_box(self, parent, label: str, init_val: str) -> tk.StringVar:
        box = ttk.Frame(parent, style="Card.TFrame")
        box.pack(side="left", expand=True, fill="x", padx=6)
        ttk.Label(box, text=label, style="KpiLabel.TLabel").pack(anchor="w")
        var = tk.StringVar(value=init_val)
        ttk.Label(box, textvariable=var, style="KpiValue.TLabel").pack(anchor="w")
        return var

    def _collect_filters(self) -> dict[str, Any]:
        return {
            "keyword": self.var_keyword.get(),
            "region": self.var_region.get(),
            "house_type": self.var_type.get(),
            "rooms": self.var_rooms.get(),
            "source": self.var_source.get(),
            "min_price": _parse_float_or_none(self.var_min_price.get()),
            "max_price": _parse_float_or_none(self.var_max_price.get()),
            "min_unit_price": _parse_float_or_none(self.var_min_unit.get()),
            "max_unit_price": _parse_float_or_none(self.var_max_unit.get()),
            "min_ping": _parse_float_or_none(self.var_min_ping.get()),
            "max_ping": _parse_float_or_none(self.var_max_ping.get()),
            "max_age": _parse_float_or_none(self.var_max_age.get()),
            "favorites_only": self.var_fav_only.get(),
        }

    def reset_filters(self) -> None:
        for v in (
            self.var_keyword,
            self.var_min_price,
            self.var_max_price,
            self.var_min_unit,
            self.var_max_unit,
            self.var_min_ping,
            self.var_max_ping,
            self.var_max_age,
        ):
            v.set("")
        self.var_region.set("全部")
        self.var_type.set("全部")
        self.var_rooms.set("不限")
        self.var_source.set("全部")
        self.var_fav_only.set(False)
        self.var_sort_label.set("總價")
        self.var_sort_dir.set("由低到高")
        self.run_search(reset_page=True)

    def _on_tree_heading_click(self, col_id: str) -> None:
        if col_id not in COL_TO_SORT_LABEL:
            return
        target_label = COL_TO_SORT_LABEL[col_id]
        if self.var_sort_label.get() == target_label:
            self.var_sort_dir.set("由高到低" if self.var_sort_dir.get() == "由低到高" else "由低到高")
        else:
            self.var_sort_label.set(target_label)
            self.var_sort_dir.set("由低到高")
        self.run_search(reset_page=True)

    def _go_page(self, target_page: int) -> None:
        clamped = max(1, min(self.total_pages, target_page))
        if clamped != self.current_page:
            self.current_page = clamped
            self.run_search(reset_page=False)

    def run_search(self, reset_page: bool = False) -> None:
        try:
            filters = self._collect_filters()
        except ValueError:
            messagebox.showwarning("輸入格式錯誤", "價格、單價、坪數與屋齡請輸入數字。")
            return

        if reset_page:
            self.current_page = 1

        sort_col = SORT_LABEL_TO_COL.get(self.var_sort_label.get(), "price_wan")
        sort_dir = "DESC" if self.var_sort_dir.get() == "由高到低" else "ASC"

        res = self.db.search_houses(
            filters=filters,
            sort_by=sort_col,
            sort_dir=sort_dir,
            page=self.current_page,
            page_size=PAGE_SIZE,
        )
        summary = res["summary"]
        total = summary["total_matches"] or 0
        self.total_pages = max(1, math.ceil(total / PAGE_SIZE))
        self.page_info_var.set(f"第 {self.current_page} / {self.total_pages} 頁 (共 {total:,} 筆)")

        self.kpi_count.set(f"{total:,} 筆")
        self.kpi_avg_price.set(f"{summary['avg_price']:,.0f} 萬" if summary["avg_price"] else "-")
        self.kpi_med_unit.set(f"{summary['median_unit_price']:.1f} 萬/坪" if summary["median_unit_price"] else "-")
        self.kpi_avg_ping.set(f"{summary['avg_ping']:.1f} 坪" if summary["avg_ping"] else "-")

        for iid in self.tree_search.get_children():
            self.tree_search.delete(iid)
        self.current_rows.clear()

        for idx, row in enumerate(res["rows"]):
            hid = row["house_id"]
            self.current_rows[hid] = row
            tags = ["odd" if idx % 2 else "even"]
            if row["source"] == "user":
                tags.append("user_src")
            self.tree_search.insert(
                "",
                "end",
                iid=hid,
                tags=tuple(tags),
                values=(
                    "★" if row["is_favorite"] else "",
                    row["region"],
                    row["title"],
                    f"{row['price_wan']:,.0f}" if row["price_wan"] is not None else "-",
                    f"{row['unit_price_wan']:.1f}" if row["unit_price_wan"] is not None else "-",
                    row["house_type"],
                    row["layout"] or "-",
                    f"{row['gross_ping']:.1f}" if row["gross_ping"] is not None else "-",
                    f"{row['age_years']:.1f}" if row["age_years"] is not None else "-",
                    row["floor_text"] or "-",
                    "自建" if row["source"] == "user" else "591",
                ),
            )

    def _on_search_select(self, _event=None) -> None:
        sel = self.tree_search.selection()
        if not sel:
            return
        row = self.current_rows.get(sel[0])
        if not row:
            return
        self.selected_house = row
        self.detail_title_var.set(f"[{row['region']}] {row['title']}")

        main_ratio = ""
        if row["main_ping"] and row["gross_ping"]:
            eff = row["main_ping"] / row["gross_ping"] * 100
            main_ratio = f" (主建佔比 {eff:.1f}%)"

        price_str = f"{row['price_wan']:,.0f} 萬" if row["price_wan"] is not None else row["price_text"]
        unit_str = f"{row['unit_price_wan']:.2f} 萬/坪" if row["unit_price_wan"] is not None else "-"
        gross_str = f"{row['gross_ping']:.2f} 坪" if row["gross_ping"] is not None else "-"
        main_str = f"{row['main_ping']:.2f} 坪{main_ratio}" if row["main_ping"] is not None else "-"

        self.detail_info_var.set(
            f"地址：{row['address']}\n"
            f"總價：{price_str}   |   單價：{unit_str}\n"
            f"房型：{row['house_type']}   |   格局：{row['layout']}\n"
            f"權狀：{gross_str}   |   主建：{main_str}\n"
            f"屋齡：{row['age_text']}   |   樓層：{row['floor_text']}   |   來源：{'自建刊登' if row['source'] == 'user' else '591'}\n"
            f"編號：{row['house_id']}"
        )
        self.btn_fav.config(text="★ 取消收藏" if row["is_favorite"] else "☆ 加入收藏")
        self._update_mortgage_display()
        self._load_thumbnail_async(row.get("image_url") or "")

    def _update_mortgage_display(self) -> None:
        if not self.selected_house or not self.selected_house.get("price_wan"):
            return
        try:
            ratio = float(self.var_loan_ratio.get())
            years = int(float(self.var_loan_years.get()))
            rate = float(self.var_loan_rate.get())
        except ValueError:
            self.mortgage_result_var.set("請輸入有效的成數、年期與利率")
            return
        price_wan = float(self.selected_house["price_wan"])
        down_wan, monthly = _calc_monthly_mortgage(price_wan, ratio, years, rate)
        loan_wan = price_wan - down_wan
        self.mortgage_result_var.set(
            f"自備款約 {down_wan:,.0f} 萬  |  貸款 {loan_wan:,.0f} 萬\n"
            f"預估每月還款：NT$ {monthly:,.0f} / 月 ({years}年, {rate:.2f}%)"
        )

    def _load_thumbnail_async(self, url: str) -> None:
        self._img_request_id += 1
        req_id = self._img_request_id
        if not url or not url.startswith("http"):
            self.current_photo = None
            self.img_label.config(image="", text="此物件未提供縮圖", height=10)
            return

        self.img_label.config(image="", text="載入圖片中...", height=10)

        def worker() -> None:
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=4) as resp:
                    raw = resp.read()
                img = Image.open(io.BytesIO(raw))
                img.thumbnail((340, 190))
                self.after(0, lambda: self._apply_thumbnail(req_id, img))
            except Exception:
                self.after(0, lambda: self._apply_thumbnail(req_id, None))

        threading.Thread(target=worker, daemon=True).start()

    def _apply_thumbnail(self, req_id: int, img: Image.Image | None) -> None:
        if req_id != self._img_request_id:
            return
        if img is None:
            self.current_photo = None
            self.img_label.config(image="", text="無法載入預覽圖片 (離線或來源限制)", height=10)
            return
        self.current_photo = ImageTk.PhotoImage(img)
        self.img_label.config(image=self.current_photo, text="", height=0)

    def _toggle_selected_favorite(self) -> None:
        if not self.selected_house:
            return
        hid = self.selected_house["house_id"]
        new_state = self.db.toggle_favorite(hid)
        self.selected_house["is_favorite"] = 1 if new_state else 0
        self.btn_fav.config(text="★ 取消收藏" if new_state else "☆ 加入收藏")
        if self.tree_search.exists(hid):
            vals = list(self.tree_search.item(hid, "values"))
            vals[0] = "★" if new_state else ""
            self.tree_search.item(hid, values=vals)
        self._refresh_header_stats()
        self.refresh_favorites_tab()

    def _add_selected_compare(self) -> None:
        if not self.selected_house:
            return
        if len(self.compare_items) >= 5 and self.selected_house["house_id"] not in self.compare_items:
            messagebox.showinfo("比較上限", "最多同時比較 5 筆物件，請先從比較表移除其他物件。")
            return
        self.compare_items[self.selected_house["house_id"]] = self.selected_house
        self.refresh_compare_table()
        messagebox.showinfo("已加入比較", f"已將「{self.selected_house['title'][:20]}...」加入比較清單（可至收藏與比較分頁檢視）。")

    def _open_selected_link(self) -> None:
        if not self.selected_house:
            return
        link = self.selected_house.get("link") or ""
        if link.startswith("http"):
            webbrowser.open(link)
        else:
            messagebox.showinfo("無外部連結", "此物件為本機自建刊登資料，沒有外部 591 連結。")

    def export_current_csv(self) -> None:
        try:
            filters = self._collect_filters()
        except ValueError:
            messagebox.showwarning("輸入格式錯誤", "請先修正篩選條件中的數字格式。")
            return
        path = filedialog.asksaveasfilename(
            title="匯出查詢結果為 CSV",
            defaultextension=".csv",
            filetypes=[("CSV 檔案", "*.csv")],
            initialfile="taoyuan_houses_export.csv",
        )
        if not path:
            return
        df = self.db.export_filtered_df(filters)
        df.to_csv(path, index=False, encoding="utf-8-sig")
        messagebox.showinfo("匯出成功", f"已匯出 {len(df):,} 筆資料至：\n{path}")

    # ================================================================== Tab 2: Sell Valuation & Listing
    def _build_sell_tab(self) -> None:
        paned = ttk.PanedWindow(self.tab_sell, orient="horizontal")
        paned.pack(fill="both", expand=True, padx=4, pady=4)

        left_card = ttk.Frame(paned, style="Card.TFrame", padding=12)
        right_card = ttk.Frame(paned, style="Card.TFrame", padding=12)
        paned.add(left_card, weight=3)
        paned.add(right_card, weight=2)

        # --- Left: Comparable Valuation
        ttk.Label(left_card, text="賣房行情估價試算 (依同區實售/待售大數據對標)", style="SectionTitle.TLabel").pack(anchor="w")

        form_row = ttk.Frame(left_card, style="Card.TFrame")
        form_row.pack(fill="x", pady=(8, 8))

        self.val_region = tk.StringVar(value=self.options["regions"][0] if self.options["regions"] else "桃園區")
        self.val_type = tk.StringVar(value="電梯大樓")
        self.val_ping = tk.StringVar(value="40")
        self.val_age = tk.StringVar(value="10")
        self.val_rooms = tk.StringVar(value="3")

        self._labeled_combo(form_row, "行政區", self.val_region, self.options["regions"], width=10)
        self._labeled_combo(form_row, "房型", self.val_type, ["全部"] + self.options["house_types"], width=10)
        self._labeled_entry(form_row, "權狀坪數*", self.val_ping, width=9)
        self._labeled_entry(form_row, "屋齡(年)", self.val_age, width=8)
        self._labeled_entry(form_row, "房數", self.val_rooms, width=6)
        ttk.Button(form_row, text="立即估價", style="Primary.TButton", command=self.run_valuation).pack(side="left", padx=6, pady=(12, 0))

        self.val_summary_var = tk.StringVar(value="輸入房屋條件後點擊「立即估價」，系統將自動比對最相似物件並估算合理總價與單價區間。")
        tk.Label(
            left_card,
            textvariable=self.val_summary_var,
            bg="#ECFDF5",
            fg="#065F46",
            font=("Microsoft JhengHei UI", 10, "bold"),
            padx=12,
            pady=10,
            justify="left",
            wraplength=760,
        ).pack(fill="x", pady=(0, 8))

        self.val_fig = Figure(figsize=(6.4, 2.5), dpi=100)
        self.val_canvas = FigureCanvasTkAgg(self.val_fig, master=left_card)
        self.val_canvas.get_tk_widget().pack(fill="x", pady=(0, 8))

        ttk.Label(left_card, text="相似對標參考案例 (雙擊開啟 591 頁面)", style="SectionTitle.TLabel").pack(anchor="w", pady=(0, 4))
        comp_cols = ("region", "title", "price_wan", "unit_price_wan", "gross_ping", "age_years", "layout")
        self.tree_comp = ttk.Treeview(left_card, columns=comp_cols, show="headings", height=9)
        for cid, head, w, anc in [
            ("region", "區域", 68, "center"),
            ("title", "對標物件標題", 280, "w"),
            ("price_wan", "開價(萬)", 80, "e"),
            ("unit_price_wan", "單價(萬/坪)", 84, "e"),
            ("gross_ping", "權狀(坪)", 76, "e"),
            ("age_years", "屋齡(年)", 68, "e"),
            ("layout", "格局", 88, "center"),
        ]:
            self.tree_comp.heading(cid, text=head)
            self.tree_comp.column(cid, width=w, anchor=anc)
        self.tree_comp.pack(fill="both", expand=True)
        self.comp_links: dict[str, str] = {}
        self.tree_comp.bind("<Double-1>", self._open_comp_link)

        # --- Right: Seller Listing Manager
        ttk.Label(right_card, text="自建賣房物件刊登與管理", style="SectionTitle.TLabel").pack(anchor="w")

        grid = ttk.Frame(right_card, style="Card.TFrame")
        grid.pack(fill="x", pady=(8, 8))

        self.sell_title = tk.StringVar()
        self.sell_region = tk.StringVar(value=self.options["regions"][0] if self.options["regions"] else "桃園區")
        self.sell_address = tk.StringVar()
        self.sell_price = tk.StringVar()
        self.sell_gross = tk.StringVar()
        self.sell_main = tk.StringVar()
        self.sell_type = tk.StringVar(value="電梯大樓")
        self.sell_rooms = tk.StringVar(value="3")
        self.sell_halls = tk.StringVar(value="2")
        self.sell_baths = tk.StringVar(value="2")
        self.sell_age = tk.StringVar()
        self.sell_floor = tk.StringVar(value="5F/12F")

        fields = [
            ("物件標題*", self.sell_title, None),
            ("行政區*", self.sell_region, self.options["regions"]),
            ("地址/路段*", self.sell_address, None),
            ("售價 (萬)*", self.sell_price, None),
            ("權狀坪數*", self.sell_gross, None),
            ("主建坪數", self.sell_main, None),
            ("房型*", self.sell_type, [t for t in self.options["house_types"] if t != "全部"]),
            ("屋齡 (年)", self.sell_age, None),
            ("樓層 (如 5F/12F)", self.sell_floor, None),
        ]
        for idx, (lbl, var, combo_vals) in enumerate(fields):
            ttk.Label(grid, text=lbl, style="Card.TLabel").grid(row=idx, column=0, sticky="w", pady=3, padx=(0, 8))
            if combo_vals is not None:
                ttk.Combobox(grid, textvariable=var, values=combo_vals, state="readonly", width=26).grid(row=idx, column=1, sticky="ew", pady=3)
            else:
                ttk.Entry(grid, textvariable=var, width=28).grid(row=idx, column=1, sticky="ew", pady=3)

        l_row_idx = len(fields)
        ttk.Label(grid, text="格局 (房/廳/衛)", style="Card.TLabel").grid(row=l_row_idx, column=0, sticky="w", pady=3)
        l_box = ttk.Frame(grid, style="Card.TFrame")
        l_box.grid(row=l_row_idx, column=1, sticky="w", pady=3)
        for v, suffix in ((self.sell_rooms, "房"), (self.sell_halls, "廳"), (self.sell_baths, "衛")):
            ttk.Entry(l_box, textvariable=v, width=4).pack(side="left")
            ttk.Label(l_box, text=suffix, style="Card.TLabel").pack(side="left", padx=(2, 8))
        grid.columnconfigure(1, weight=1)

        btn_bar = ttk.Frame(right_card, style="Card.TFrame")
        btn_bar.pack(fill="x", pady=(4, 10))
        ttk.Button(btn_bar, text="發布 / 儲存上架", style="Primary.TButton", command=self.save_user_listing).pack(side="left", padx=(0, 6))
        ttk.Button(btn_bar, text="清空重填", style="Secondary.TButton", command=self.clear_sell_form).pack(side="left", padx=(0, 6))
        ttk.Button(btn_bar, text="下架刪除選取", style="Danger.TButton", command=self.delete_selected_user_listing).pack(side="right")

        ttk.Label(right_card, text="已發布的自建物件 (點選可載入編輯)", style="SectionTitle.TLabel").pack(anchor="w", pady=(4, 4))
        self.tree_user = ttk.Treeview(right_card, columns=("region", "title", "price_wan", "gross_ping"), show="headings", height=9)
        for cid, head, w, anc in [
            ("region", "區域", 66, "center"),
            ("title", "標題", 200, "w"),
            ("price_wan", "售價(萬)", 72, "e"),
            ("gross_ping", "權狀(坪)", 72, "e"),
        ]:
            self.tree_user.heading(cid, text=head)
            self.tree_user.column(cid, width=w, anchor=anc)
        self.tree_user.pack(fill="both", expand=True)
        self.tree_user.bind("<<TreeviewSelect>>", self._on_select_user_listing)
        self.user_rows_map: dict[str, dict[str, Any]] = {}

    def run_valuation(self) -> None:
        try:
            ping = float(self.val_ping.get())
            if ping <= 0:
                raise ValueError
            age = _parse_float_or_none(self.val_age.get())
            rooms_f = _parse_float_or_none(self.val_rooms.get())
            rooms = int(rooms_f) if rooms_f is not None else None
        except ValueError:
            messagebox.showwarning("格式錯誤", "權狀坪數必須大於 0，屋齡與房數請輸入數字。")
            return

        res = self.db.estimate_valuation(
            region=self.val_region.get(),
            house_type=self.val_type.get(),
            gross_ping=ping,
            age_years=age,
            rooms=rooms,
        )
        if res["count"] == 0:
            self.val_summary_var.set("找不到足夠的相似案例，請放寬行政區或房型條件。")
            render_valuation_hist(self.val_fig, [], 0, 0, 0, "無資料")
            self.val_canvas.draw()
            return

        self.val_summary_var.set(
            f"對標基準：{res['tier']}（共 {res['count']:,} 筆相似物件）\n"
            f"建議每坪單價區間：{res['q25_unit']:.1f} ~ {res['q75_unit']:.1f} 萬/坪（中位數 {res['median_unit']:.1f} 萬/坪｜平均 {res['mean_unit']:.1f} 萬/坪）\n"
            f"推算 {ping:g} 坪合理總價：{res['est_low_total']:,.0f} ~ {res['est_high_total']:,.0f} 萬（合理中位價約 {res['est_mid_total']:,.0f} 萬）"
        )
        render_valuation_hist(
            self.val_fig,
            res["unit_prices"],
            res["q25_unit"],
            res["median_unit"],
            res["q75_unit"],
            f"{self.val_region.get()} {self.val_type.get()} 對標單價分布",
        )
        self.val_canvas.draw()

        for iid in self.tree_comp.get_children():
            self.tree_comp.delete(iid)
        self.comp_links.clear()
        for r in res["comparables"]:
            hid = r["house_id"]
            self.comp_links[hid] = r.get("link") or ""
            self.tree_comp.insert(
                "",
                "end",
                iid=hid,
                values=(
                    r["region"],
                    r["title"],
                    f"{r['price_wan']:,.0f}",
                    f"{r['unit_price_wan']:.1f}",
                    f"{r['gross_ping']:.1f}",
                    f"{r['age_years']:.1f}" if r["age_years"] is not None else "-",
                    r["layout"] or "-",
                ),
            )

    def _open_comp_link(self, _event=None) -> None:
        sel = self.tree_comp.selection()
        if not sel:
            return
        link = self.comp_links.get(sel[0], "")
        if link.startswith("http"):
            webbrowser.open(link)

    def save_user_listing(self) -> None:
        try:
            title = self.sell_title.get().strip()
            address = self.sell_address.get().strip()
            if not title or not address:
                raise ValueError("請填寫物件標題與地址。")
            price = float(self.sell_price.get())
            gross = float(self.sell_gross.get())
            if price <= 0 or gross <= 0:
                raise ValueError("售價與權狀坪數必須大於 0。")
            payload = {
                "house_id": self.editing_user_house_id,
                "title": title,
                "region": self.sell_region.get(),
                "address": address,
                "price_wan": price,
                "gross_ping": gross,
                "main_ping": _parse_float_or_none(self.sell_main.get()),
                "house_type": self.sell_type.get(),
                "rooms": _parse_float_or_none(self.sell_rooms.get()),
                "halls": _parse_float_or_none(self.sell_halls.get()),
                "baths": _parse_float_or_none(self.sell_baths.get()),
                "age_years": _parse_float_or_none(self.sell_age.get()),
                "floor_text": self.sell_floor.get().strip() or "-",
            }
        except ValueError as exc:
            messagebox.showwarning("表單檢查", str(exc) if "請" in str(exc) or "必" in str(exc) else "售價、坪數、屋齡與格局請填入數字。")
            return

        self.db.upsert_user_listing(payload)
        self.clear_sell_form()
        self.refresh_user_listings_table()
        self._refresh_header_stats()
        self.run_search(reset_page=False)
        messagebox.showinfo("上架成功", "賣房物件已儲存並同步至查詢資料庫！")

    def clear_sell_form(self) -> None:
        self.editing_user_house_id = None
        for v in (self.sell_title, self.sell_address, self.sell_price, self.sell_gross, self.sell_main, self.sell_age):
            v.set("")
        self.sell_rooms.set("3")
        self.sell_halls.set("2")
        self.sell_baths.set("2")
        self.sell_floor.set("5F/12F")

    def refresh_user_listings_table(self) -> None:
        for iid in self.tree_user.get_children():
            self.tree_user.delete(iid)
        self.user_rows_map.clear()
        for r in self.db.get_user_listings():
            self.user_rows_map[r["house_id"]] = r
            self.tree_user.insert(
                "",
                "end",
                iid=r["house_id"],
                values=(r["region"], r["title"], f"{r['price_wan']:,.0f}", f"{r['gross_ping']:.1f}"),
            )

    def _on_select_user_listing(self, _event=None) -> None:
        sel = self.tree_user.selection()
        if not sel:
            return
        r = self.user_rows_map.get(sel[0])
        if not r:
            return
        self.editing_user_house_id = r["house_id"]
        self.sell_title.set(r["title"])
        self.sell_region.set(r["region"])
        self.sell_address.set(r["address"])
        self.sell_price.set(f"{r['price_wan']:g}")
        self.sell_gross.set(f"{r['gross_ping']:g}")
        self.sell_main.set(f"{r['main_ping']:g}" if r["main_ping"] is not None else "")
        self.sell_type.set(r["house_type"])
        self.sell_rooms.set(str(r["rooms"]) if r["rooms"] is not None else "")
        self.sell_halls.set(str(r["halls"]) if r["halls"] is not None else "")
        self.sell_baths.set(str(r["baths"]) if r["baths"] is not None else "")
        self.sell_age.set(f"{r['age_years']:g}" if r["age_years"] is not None else "")
        self.sell_floor.set(r["floor_text"] or "-")

    def delete_selected_user_listing(self) -> None:
        sel = self.tree_user.selection()
        if not sel:
            messagebox.showinfo("提示", "請先從下方列表選取要刪除的自建物件。")
            return
        hid = sel[0]
        if not messagebox.askyesno("確認刪除", "確定要下架並刪除此筆自建賣房物件嗎？"):
            return
        self.db.delete_user_listing(hid)
        self.clear_sell_form()
        self.refresh_user_listings_table()
        self._refresh_header_stats()
        self.run_search(reset_page=False)

    # ================================================================== Tab 3: Data Visualization
    def _build_charts_tab(self) -> None:
        ctrl = ttk.Frame(self.tab_charts, style="Card.TFrame", padding=10)
        ctrl.pack(fill="x", padx=4, pady=(4, 6))

        self.chart_mode = tk.StringVar(value=CHART_MODES[0])
        self.chart_region = tk.StringVar(value="全部")
        self.chart_type = tk.StringVar(value="全部")
        self.chart_clip = tk.BooleanVar(value=True)

        self._labeled_combo(ctrl, "圖表主題", self.chart_mode, CHART_MODES, width=18)
        self._labeled_combo(ctrl, "行政區篩選", self.chart_region, ["全部"] + self.options["regions"], width=11)
        self._labeled_combo(ctrl, "房型篩選", self.chart_type, ["全部"] + self.options["house_types"], width=11)
        ttk.Checkbutton(ctrl, text="排除極端離群值 (1%~99%)", variable=self.chart_clip, command=self.refresh_analytics).pack(
            side="left", padx=12, pady=(14, 0)
        )
        ttk.Button(ctrl, text="套用目前買房搜尋區域/房型", style="Secondary.TButton", command=self._sync_chart_filters_from_search).pack(
            side="right", padx=4, pady=(10, 0)
        )
        ttk.Button(ctrl, text="重新繪製圖表", style="Primary.TButton", command=self.refresh_analytics).pack(
            side="right", padx=4, pady=(10, 0)
        )

        # Bind combo changes to auto-refresh
        for child in ctrl.winfo_children():
            for sub in child.winfo_children():
                if isinstance(sub, ttk.Combobox):
                    sub.bind("<<ComboboxSelected>>", lambda _e: self.refresh_analytics())

        self.chart_stats_var = tk.StringVar(value="")
        tk.Label(
            self.tab_charts,
            textvariable=self.chart_stats_var,
            bg="#FFFFFF",
            fg="#1E293B",
            font=("Microsoft JhengHei UI", 9, "bold"),
            padx=12,
            pady=6,
            anchor="w",
        ).pack(fill="x", padx=4, pady=(0, 6))

        canvas_card = ttk.Frame(self.tab_charts, style="Card.TFrame", padding=6)
        canvas_card.pack(fill="both", expand=True, padx=4, pady=(0, 4))

        self.analytics_fig = Figure(figsize=(11.5, 6.2), dpi=100)
        self.analytics_canvas = FigureCanvasTkAgg(self.analytics_fig, master=canvas_card)
        toolbar = NavigationToolbar2Tk(self.analytics_canvas, canvas_card)
        toolbar.update()
        toolbar.pack(side="top", fill="x")
        self.analytics_canvas.get_tk_widget().pack(fill="both", expand=True)

    def _sync_chart_filters_from_search(self) -> None:
        self.chart_region.set(self.var_region.get())
        self.chart_type.set(self.var_type.get())
        self.refresh_analytics()

    def refresh_analytics(self) -> None:
        reg = self.chart_region.get()
        ht = self.chart_type.get()
        mode = self.chart_mode.get()
        df = self.db.get_analytics_df(region=reg, house_type=ht, clip_outliers=self.chart_clip.get())
        if df.empty:
            self.chart_stats_var.set("目前篩選條件無資料")
        else:
            self.chart_stats_var.set(
                f"統計範圍：行政區 [{reg}] | 房型 [{ht}]  —  有效樣本 {len(df):,} 筆  |  "
                f"總價中位數 {df['price_wan'].median():,.0f} 萬 (平均 {df['price_wan'].mean():,.0f} 萬)  |  "
                f"單價中位數 {df['unit_price_wan'].median():.1f} 萬/坪 (平均 {df['unit_price_wan'].mean():.1f} 萬/坪)  |  "
                f"平均權狀 {df['gross_ping'].mean():.1f} 坪"
            )
        render_analytics_chart(self.analytics_fig, df, mode=mode, subtitle=f"{reg} / {ht} — {mode}")
        self.analytics_canvas.draw()

    # ================================================================== Tab 4: Favorites & Compare
    def _build_favorites_tab(self) -> None:
        paned = ttk.PanedWindow(self.tab_favs, orient="vertical")
        paned.pack(fill="both", expand=True, padx=4, pady=4)

        fav_card = ttk.Frame(paned, style="Card.TFrame", padding=10)
        cmp_card = ttk.Frame(paned, style="Card.TFrame", padding=10)
        paned.add(fav_card, weight=1)
        paned.add(cmp_card, weight=1)

        fav_top = ttk.Frame(fav_card, style="Card.TFrame")
        fav_top.pack(fill="x", pady=(0, 6))
        ttk.Label(fav_top, text="我的收藏清單", style="SectionTitle.TLabel").pack(side="left")
        ttk.Button(fav_top, text="取消收藏選取", style="Danger.TButton", command=self._remove_selected_favorite).pack(side="right", padx=4)
        ttk.Button(fav_top, text="加入比較", style="Secondary.TButton", command=self._add_fav_to_compare).pack(side="right", padx=4)
        ttk.Button(fav_top, text="開啟 591 網頁", style="Primary.TButton", command=self._open_fav_link).pack(side="right", padx=4)

        cols = ("region", "title", "price_wan", "unit_price_wan", "house_type", "layout", "gross_ping", "age_years", "floor_text")
        self.tree_fav = ttk.Treeview(fav_card, columns=cols, show="headings")
        for cid, head, w, anc in [
            ("region", "區域", 72, "center"),
            ("title", "標題", 340, "w"),
            ("price_wan", "總價(萬)", 84, "e"),
            ("unit_price_wan", "單價(萬/坪)", 88, "e"),
            ("house_type", "房型", 82, "center"),
            ("layout", "格局", 92, "center"),
            ("gross_ping", "權狀(坪)", 76, "e"),
            ("age_years", "屋齡(年)", 70, "e"),
            ("floor_text", "樓層", 78, "center"),
        ]:
            self.tree_fav.heading(cid, text=head)
            self.tree_fav.column(cid, width=w, anchor=anc)
        self.tree_fav.pack(fill="both", expand=True)
        self.fav_rows_map: dict[str, dict[str, Any]] = {}

        # Compare matrix
        cmp_top = ttk.Frame(cmp_card, style="Card.TFrame")
        cmp_top.pack(fill="x", pady=(0, 6))
        ttk.Label(cmp_top, text="物件規格並排比較 (最多 5 筆)", style="SectionTitle.TLabel").pack(side="left")
        ttk.Button(cmp_top, text="清空比較清單", style="Secondary.TButton", command=self._clear_compare).pack(side="right", padx=4)

        self.tree_cmp = ttk.Treeview(cmp_card, show="headings")
        self.tree_cmp.pack(fill="both", expand=True)
        self.refresh_compare_table()

    def refresh_favorites_tab(self) -> None:
        for iid in self.tree_fav.get_children():
            self.tree_fav.delete(iid)
        self.fav_rows_map.clear()
        for r in self.db.get_favorites():
            self.fav_rows_map[r["house_id"]] = r
            self.tree_fav.insert(
                "",
                "end",
                iid=r["house_id"],
                values=(
                    r["region"],
                    r["title"],
                    f"{r['price_wan']:,.0f}" if r["price_wan"] is not None else "-",
                    f"{r['unit_price_wan']:.1f}" if r["unit_price_wan"] is not None else "-",
                    r["house_type"],
                    r["layout"] or "-",
                    f"{r['gross_ping']:.1f}" if r["gross_ping"] is not None else "-",
                    f"{r['age_years']:.1f}" if r["age_years"] is not None else "-",
                    r["floor_text"] or "-",
                ),
            )

    def _remove_selected_favorite(self) -> None:
        sel = self.tree_fav.selection()
        if not sel:
            return
        self.db.toggle_favorite(sel[0])
        self.refresh_favorites_tab()
        self._refresh_header_stats()
        self.run_search(reset_page=False)

    def _add_fav_to_compare(self) -> None:
        sel = self.tree_fav.selection()
        if not sel:
            return
        row = self.fav_rows_map.get(sel[0])
        if not row:
            return
        if len(self.compare_items) >= 5 and row["house_id"] not in self.compare_items:
            messagebox.showinfo("比較上限", "最多同時比較 5 筆物件。")
            return
        self.compare_items[row["house_id"]] = row
        self.refresh_compare_table()

    def _open_fav_link(self) -> None:
        sel = self.tree_fav.selection()
        if not sel:
            return
        row = self.fav_rows_map.get(sel[0])
        if row and (row.get("link") or "").startswith("http"):
            webbrowser.open(row["link"])

    def _clear_compare(self) -> None:
        self.compare_items.clear()
        self.refresh_compare_table()

    def refresh_compare_table(self) -> None:
        for iid in self.tree_cmp.get_children():
            self.tree_cmp.delete(iid)
        items = list(self.compare_items.values())
        if not items:
            self.tree_cmp["columns"] = ("hint",)
            self.tree_cmp.heading("hint", text="比較項目")
            self.tree_cmp.column("hint", width=500, anchor="w")
            self.tree_cmp.insert("", "end", values=("請在「買房智慧查詢」或「我的收藏」點選物件並按「加入比較」",))
            return

        col_ids = ["metric"] + [f"item_{i}" for i in range(len(items))]
        self.tree_cmp["columns"] = col_ids
        self.tree_cmp.heading("metric", text="比較指標")
        self.tree_cmp.column("metric", width=130, anchor="w")
        for i, item in enumerate(items):
            cid = f"item_{i}"
            self.tree_cmp.heading(cid, text=f"{item['region']} | {item['title'][:14]}")
            self.tree_cmp.column(cid, width=210, anchor="center")

        metrics = [
            ("地址", lambda x: x["address"]),
            ("總價 (萬)", lambda x: f"{x['price_wan']:,.0f} 萬" if x["price_wan"] is not None else "-"),
            ("每坪單價", lambda x: f"{x['unit_price_wan']:.2f} 萬/坪" if x["unit_price_wan"] is not None else "-"),
            ("權狀坪數", lambda x: f"{x['gross_ping']:.2f} 坪" if x["gross_ping"] is not None else "-"),
            ("主建坪數", lambda x: f"{x['main_ping']:.2f} 坪" if x["main_ping"] is not None else "-"),
            (
                "主建佔比",
                lambda x: f"{(x['main_ping'] / x['gross_ping'] * 100):.1f}%"
                if x["main_ping"] and x["gross_ping"]
                else "-",
            ),
            ("房型", lambda x: x["house_type"]),
            ("格局", lambda x: x["layout"] or "-"),
            ("屋齡", lambda x: x["age_text"] or "-"),
            ("樓層", lambda x: x["floor_text"] or "-"),
        ]
        for label, getter in metrics:
            self.tree_cmp.insert("", "end", values=[label] + [getter(it) for it in items])


def main() -> None:
    _enable_high_dpi()
    app = HouseApp()
    app.mainloop()


if __name__ == "__main__":
    main()
