#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Giao diện chọn chi tiết video — Tool auto-upload Tripc (Bước 3/4).

Tái hiện trang "Thêm chi tiết" trên tripc.vn/tripc-select/create:
- Toàn bộ danh mục + loại chi tiết đọc từ danh-muc.json lúc chạy (không hardcode).
- Video lấy từ hàng đợi trong hang-doi-dang.md.
- Địa điểm / mô tả / hashtag của từng video đọc từ danh-sach-video.md.
- Lựa chọn được lưu ra lua-chon.json (theo từng video) để bước
  automation dùng sau.
- Nút "Áp dụng cho tất cả video": áp danh mục + loại chi tiết đang
  chọn cho mọi video trong hàng đợi.

Chạy:  python3 tripc_tool_ui.py
"""

import json
import os
import re
import tkinter as tk
import tkinter.font as tkfont
from tkinter import messagebox, simpledialog, ttk

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(BASE_DIR, "danh-muc.json")
QUEUE_FILE = os.path.join(BASE_DIR, "hang-doi-dang.md")
VIDEO_LIST_FILE = os.path.join(BASE_DIR, "danh-sach-video.md")
OUTPUT_FILE = os.path.join(BASE_DIR, "lua-chon.json")

BLUE = "#2563eb"
BLUE_LIGHT = "#dbeafe"
BORDER = "#d1d5db"
GREY = "#6b7280"


def load_data():
    """Đọc toàn bộ dữ liệu danh mục từ danh-muc.json."""
    with open(DATA_FILE, encoding="utf-8") as f:
        return json.load(f)


def parse_queue():
    """Đọc tên các video chờ đăng trong hang-doi-dang.md."""
    videos = []
    if not os.path.exists(QUEUE_FILE):
        return videos
    in_section = False
    with open(QUEUE_FILE, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line.startswith("##"):
                in_section = "Video chờ đăng" in line
                continue
            if in_section and line.startswith("- "):
                name = line[2:].strip()
                if name.lower().endswith(".mp4"):
                    videos.append(name)
    return videos


def parse_video_list():
    """Đọc danh-sach-video.md -> {ten_file: {dia_diem, mo_ta, hashtag[], gia_tu}}."""
    result = {}
    if not os.path.exists(VIDEO_LIST_FILE):
        return result
    current = None
    with open(VIDEO_LIST_FILE, encoding="utf-8") as f:
        for raw in f:
            line = raw.strip()
            if line.startswith("## "):
                current = line[3:].strip()
                result[current] = {"dia_diem": "", "mo_ta": "",
                                   "hashtag": [], "gia_tu": ""}
            elif current and line.startswith("- "):
                body = line[2:].strip()
                if body.startswith("Địa điểm:"):
                    result[current]["dia_diem"] = body[len("Địa điểm:"):].strip()
                elif body.startswith("Mô tả:"):
                    result[current]["mo_ta"] = body[len("Mô tả:"):].strip()
                elif body.startswith("Hashtag:"):
                    tags = body[len("Hashtag:"):].strip()
                    if tags and tags != "(chưa có)":
                        result[current]["hashtag"] = [
                            t for t in re.split(r"[,\s]+", tags) if t
                        ]
                elif body.startswith("Giá từ:"):
                    result[current]["gia_tu"] = body[len("Giá từ:"):].strip()
    return result


class TripcToolUI(tk.Tk):
    def __init__(self, data, queue, video_info):
        super().__init__()
        self.data = data
        self.queue = queue
        self.video_info = video_info
        self.categories = data["categories"]
        self.caption_max = data["caption"].get("max_chars", 1000)
        self.caption_placeholder = data["caption"].get(
            "placeholder", "Điểm nổi bật là gì? (tùy chọn)"
        )

        self.selected_category = None      # dict danh mục đang chọn
        self.selected_details = []         # loại chi tiết đã chọn (kể cả loại khác)
        self.custom_details = []           # loại khác do người dùng tự thêm
        self.selected_hashtags = []        # hashtag đã chọn
        self.custom_hashtags = []          # hashtag tự thêm
        self._caption_is_placeholder = True

        self.title("Tripc — Thêm chi tiết video (Bước 3/4)")
        self.geometry("920x840")
        self.minsize(760, 600)

        self._build_layout()
        self._build_header()
        self._build_video_picker()
        self._build_caption()
        self._build_categories()
        self._build_details()
        self._build_rent_fields()
        self._build_common_fields()
        self._build_location()
        self._build_buttons()
        # Chọn sẵn video đầu tiên trong hàng đợi (sau khi mọi ô nhập
        # đã được tạo xong) để điền sẵn địa điểm / mô tả / hashtag.
        if self.queue:
            self.video_var.set(self.queue[0])
            self._on_video_selected()

    # ---------- khung cuộn chính ----------

    def _build_layout(self):
        outer = tk.Frame(self)
        outer.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(outer, highlightthickness=0)
        vbar = ttk.Scrollbar(outer, orient="vertical",
                             command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=vbar.set)
        vbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.main = tk.Frame(self.canvas, padx=18, pady=12)
        self._canvas_window = self.canvas.create_window(
            (0, 0), window=self.main, anchor="nw")
        self.main.bind("<Configure>",
                       lambda e: self.canvas.configure(
                           scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", self._on_canvas_resize)
        self.canvas.bind_all("<MouseWheel>", self._on_mousewheel)

    def _on_canvas_resize(self, event):
        self.canvas.itemconfig(self._canvas_window, width=event.width)

    def _on_mousewheel(self, event):
        self.canvas.yview_scroll(int(-event.delta / 120), "units")

    # ---------- tiện ích ----------

    def _section(self, text):
        lbl = tk.Label(self.main, text=text, font=("Segoe UI", 11, "bold"),
                       anchor="w")
        lbl.pack(fill="x", pady=(14, 4))
        return lbl

    def _hint(self, text):
        lbl = tk.Label(self.main, text=text, fg=GREY,
                       font=("Segoe UI", 9), anchor="w", wraplength=840,
                       justify="left")
        lbl.pack(fill="x", pady=(0, 4))
        return lbl

    def _flow_chips(self, parent, chips):
        """Xếp các chip thành nhiều hàng, tự xuống dòng theo chiều rộng.

        chips: list dict {label, selected, command, dashed}
        """
        for child in parent.winfo_children():
            child.destroy()
        font = tkfont.Font(font=("Segoe UI", 10))
        max_w = 830
        row = tk.Frame(parent)
        row.pack(fill="x", anchor="w")
        x = 0
        for spec in chips:
            w = font.measure(spec["label"]) + 30
            if x + w > max_w and x > 0:
                row = tk.Frame(parent)
                row.pack(fill="x", anchor="w")
                x = 0
            if spec.get("dashed"):
                btn = tk.Button(row, text=spec["label"], fg=GREY, bg="white",
                                relief="groove", borderwidth=1,
                                font=("Segoe UI", 10),
                                padx=10, pady=4, cursor="hand2",
                                command=spec["command"])
            elif spec.get("selected"):
                btn = tk.Button(row, text=spec["label"], fg="white",
                                bg=BLUE, relief="solid", borderwidth=1,
                                font=("Segoe UI", 10),
                                padx=10, pady=4, cursor="hand2",
                                command=spec["command"])
            else:
                btn = tk.Button(row, text=spec["label"], fg="black",
                                bg="white", relief="solid", borderwidth=1,
                                font=("Segoe UI", 10),
                                padx=10, pady=4, cursor="hand2",
                                command=spec["command"])
            btn.pack(side="left", padx=3, pady=3)
            x += w + 6

    # ---------- tiêu đề ----------

    def _build_header(self):
        tk.Label(self.main, text=self.data.get("step_title", ""),
                 font=("Segoe UI", 15, "bold"), anchor="w").pack(fill="x")
        tk.Label(self.main, text=self.data.get("step_subtitle", ""),
                 fg=GREY, font=("Segoe UI", 10), anchor="w").pack(fill="x")

    # ---------- chọn video ----------

    def _build_video_picker(self):
        self._section("Video cần đăng")
        row = tk.Frame(self.main)
        row.pack(fill="x")
        self.video_var = tk.StringVar()
        self.video_combo = ttk.Combobox(row, textvariable=self.video_var,
                                        values=self.queue, state="readonly",
                                        width=70)
        self.video_combo.pack(side="left", fill="x", expand=True)
        self.video_combo.bind("<<ComboboxSelected>>",
                              self._on_video_selected)
        tk.Label(row, text=f"{len(self.queue)} video đang chờ đăng",
                 fg=GREY, font=("Segoe UI", 9)).pack(side="left", padx=8)
        if not self.queue:
            self._hint("Chưa có video trong hàng đợi — xem hang-doi-dang.md.")

    def _on_video_selected(self, event=None):
        name = self.video_var.get()
        # Danh mục + loại chi tiết đã lưu cho video này (kể cả khi đã
        # "Áp dụng cho tất cả video") — nạp trước để video chưa có trong
        # danh-sach-video.md vẫn hiện đúng lựa chọn đã lưu.
        self._load_video_choice(name)
        info = self.video_info.get(name)
        if not info:
            return
        # Địa điểm: điền sẵn từ file danh sách video
        dia_diem = info.get("dia_diem", "")
        if dia_diem and dia_diem != "(chưa có)":
            self.location_var.set(dia_diem)
        # Mô tả: điền sẵn nếu đã có
        mo_ta = info.get("mo_ta", "")
        if mo_ta and mo_ta != "(chưa có)":
            self._set_caption(mo_ta)
        # Hashtag: điền sẵn nếu đã có
        for tag in info.get("hashtag", []):
            tag = tag if tag.startswith("#") else "#" + tag
            if tag not in self.selected_hashtags:
                self.selected_hashtags.append(tag)
                if tag not in self.custom_hashtags:
                    self.custom_hashtags.append(tag)
        # Giá từ: điền sẵn nếu Gemini đã tìm được giá
        gia = info.get("gia_tu", "")
        if gia and gia != "(chưa có)":
            self.price_var.set(gia)
        self._refresh_hashtag_chips()

    # ---------- mô tả ngắn ----------

    def _build_caption(self):
        head = tk.Frame(self.main)
        head.pack(fill="x", pady=(14, 4))
        tk.Label(head, text=self.data["caption"].get("label", "Mô tả ngắn"),
                 font=("Segoe UI", 11, "bold")).pack(side="left")
        self.counter_var = tk.StringVar(value=f"0/{self.caption_max}")
        tk.Label(head, textvariable=self.counter_var, fg=GREY,
                 font=("Segoe UI", 9)).pack(side="right")
        self.caption = tk.Text(self.main, height=4, wrap="word",
                               font=("Segoe UI", 10), relief="solid",
                               borderwidth=1)
        self.caption.pack(fill="x")
        self.caption.insert("1.0", self.caption_placeholder)
        self.caption.config(fg=GREY)
        self.caption.bind("<FocusIn>", self._caption_focus_in)
        self.caption.bind("<FocusOut>", self._caption_focus_out)
        self.caption.bind("<KeyRelease>", self._on_caption_change)

    def _caption_focus_in(self, event=None):
        if self._caption_is_placeholder:
            self.caption.delete("1.0", "end")
            self.caption.config(fg="black")
            self._caption_is_placeholder = False

    def _caption_focus_out(self, event=None):
        if not self.caption.get("1.0", "end-1c").strip():
            self.caption.delete("1.0", "end")
            self.caption.insert("1.0", self.caption_placeholder)
            self.caption.config(fg=GREY)
            self._caption_is_placeholder = True
        self._on_caption_change()

    def _caption_text(self):
        if self._caption_is_placeholder:
            return ""
        return self.caption.get("1.0", "end-1c")

    def _set_caption(self, text):
        self.caption.delete("1.0", "end")
        self.caption.insert("1.0", text)
        self.caption.config(fg="black")
        self._caption_is_placeholder = False
        self._on_caption_change()

    def _on_caption_change(self, event=None):
        text = self._caption_text()
        if len(text) > self.caption_max:
            self.caption.delete(f"1.0+{self.caption_max}c", "end")
            text = self._caption_text()
        self.counter_var.set(f"{len(text)}/{self.caption_max}")

    # ---------- danh mục ----------

    def _build_categories(self):
        self._section("Danh mục")
        frame = tk.Frame(self.main)
        frame.pack(fill="x")
        self.cat_canvas = tk.Canvas(frame, height=46, highlightthickness=0)
        hbar = ttk.Scrollbar(frame, orient="horizontal",
                             command=self.cat_canvas.xview)
        self.cat_canvas.configure(xscrollcommand=hbar.set)
        self.cat_canvas.pack(fill="x")
        hbar.pack(fill="x")
        inner = tk.Frame(self.cat_canvas)
        self.cat_canvas.create_window((0, 0), window=inner, anchor="nw")
        inner.bind("<Configure>", lambda e: self.cat_canvas.configure(
            scrollregion=self.cat_canvas.bbox("all")))
        self.cat_buttons = {}
        for cat in self.categories:
            name = cat["name"]
            btn = tk.Button(inner, text=name, fg="black", bg="white",
                            relief="solid", borderwidth=1,
                            font=("Segoe UI", 10), padx=12, pady=6,
                            cursor="hand2",
                            command=lambda n=name: self._select_category(n))
            btn.pack(side="left", padx=3, pady=3)
            self.cat_buttons[name] = btn

    def _select_category(self, name):
        for cat_name, btn in self.cat_buttons.items():
            if cat_name == name:
                btn.config(bg=BLUE, fg="white")
            else:
                btn.config(bg="white", fg="black")
        self.selected_category = next(
            c for c in self.categories if c["name"] == name)
        self.selected_details = []
        self._refresh_detail_chips()
        self._refresh_hashtag_chips()
        self._toggle_rent_fields()

    # ---------- loại chi tiết ----------

    def _build_details(self):
        self.detail_label_var = tk.StringVar(value="Loại chi tiết (tùy chọn)")
        tk.Label(self.main, textvariable=self.detail_label_var,
                 font=("Segoe UI", 11, "bold"),
                 anchor="w").pack(fill="x", pady=(14, 4))
        self.detail_frame = tk.Frame(self.main)
        self.detail_frame.pack(fill="x")
        self.detail_note_var = tk.StringVar()
        tk.Label(self.main, textvariable=self.detail_note_var, fg=GREY,
                 font=("Segoe UI", 9), anchor="w", wraplength=840,
                 justify="left").pack(fill="x")
        self._hint("Chọn một danh mục ở trên để xem loại chi tiết.")
        self._hint("Nút \"Áp dụng cho tất cả video\" ở cuối trang sẽ áp "
                   "danh mục + loại chi tiết đang chọn cho mọi video "
                   "trong hàng đợi.")

    def _refresh_detail_chips(self):
        cat = self.selected_category
        if not cat:
            return
        self.detail_label_var.set(cat.get("detail_label",
                                          "Loại chi tiết (tùy chọn)"))
        self.detail_note_var.set(cat.get("note", ""))
        chips = []
        for d in cat["details"]:
            chips.append({
                "label": d,
                "selected": d in self.selected_details,
                "command": lambda v=d: self._toggle_detail(v),
            })
        for d in self.custom_details:
            chips.append({
                "label": d,
                "selected": d in self.selected_details,
                "command": lambda v=d: self._toggle_detail(v),
            })
        if cat.get("has_add_other"):
            chips.append({
                "label": "+ Thêm loại khác",
                "dashed": True,
                "command": self._add_custom_detail,
            })
        self._flow_chips(self.detail_frame, chips)

    def _toggle_detail(self, value):
        if value in self.selected_details:
            self.selected_details.remove(value)
        else:
            self.selected_details.append(value)
        self._refresh_detail_chips()

    def _add_custom_detail(self):
        value = simpledialog.askstring("Thêm loại khác",
                                       "Nhập loại chi tiết:")
        if value:
            value = value.strip()
            if value and value not in self.custom_details:
                self.custom_details.append(value)
            if value and value not in self.selected_details:
                self.selected_details.append(value)
            self._refresh_detail_chips()

    # ---------- trường riêng của Nhà ở ----------

    def _build_rent_fields(self):
        self.rent_frame = tk.Frame(self.main)
        tk.Label(self.rent_frame, text="Giá thuê từ",
                 font=("Segoe UI", 11, "bold"), anchor="w").pack(fill="x")
        row = tk.Frame(self.rent_frame)
        row.pack(fill="x", pady=(0, 6))
        self.rent_price_var = tk.StringVar()
        vcmd = (self.register(lambda s: s == "" or s.isdigit()), "%P")
        tk.Entry(row, textvariable=self.rent_price_var, width=20,
                 validate="key", validatecommand=vcmd).pack(side="left")
        tk.Label(row, text="VND", fg=GREY).pack(side="left", padx=6)
        self.rent_unit_var = tk.StringVar(value="/ngày")
        ttk.Combobox(row, textvariable=self.rent_unit_var,
                     values=["/ngày", "/tuần", "/tháng"],
                     state="readonly", width=8).pack(side="left", padx=6)
        tk.Label(self.rent_frame, text="Trống từ ngày",
                 font=("Segoe UI", 11, "bold"), anchor="w").pack(fill="x")
        self.available_var = tk.StringVar()
        tk.Entry(self.rent_frame, textvariable=self.available_var,
                 width=20).pack(anchor="w")
        tk.Label(self.rent_frame,
                 text="Phòng đang có người thuê? Chọn ngày trống lại. "
                      "Để trống = Available now.",
                 fg=GREY, font=("Segoe UI", 9), anchor="w").pack(fill="x")

    def _toggle_rent_fields(self):
        if self.selected_category and self.selected_category["name"] == "Nhà ở":
            self.rent_frame.pack(fill="x", pady=(10, 0),
                                 before=self._price_section_label)
        else:
            self.rent_frame.pack_forget()

    # ---------- trường chung ----------

    def _build_common_fields(self):
        self._price_section_label = self._section("Giá từ (tùy chọn)")
        row = tk.Frame(self.main)
        row.pack(fill="x")
        self.price_var = tk.StringVar()
        vcmd = (self.register(lambda s: s == "" or s.isdigit()), "%P")
        tk.Entry(row, textvariable=self.price_var, width=20,
                 validate="key", validatecommand=vcmd).pack(side="left")
        tk.Label(row, text="VND", fg=GREY).pack(side="left", padx=6)

        self._section("Đường dẫn đặt chỗ / mua (tùy chọn)")
        self.booking_url_var = tk.StringVar()
        tk.Entry(self.main, textvariable=self.booking_url_var).pack(fill="x")
        self._hint("Người xem bấm nút \"Book now\" sẽ được dẫn tới trang "
                   "này để đặt/mua.")

        self._section("Có chương trình giảm giá?")
        self.discount_var = tk.BooleanVar(value=False)
        tk.Checkbutton(self.main, text="Đang giảm giá",
                       variable=self.discount_var).pack(anchor="w")

        self._section("Hashtag")
        add_btn = tk.Button(self.main, text="+ Thêm hashtag", fg=GREY,
                            bg="white", relief="groove", borderwidth=1,
                            font=("Segoe UI", 10), padx=10, pady=4,
                            cursor="hand2", command=self._add_custom_hashtag)
        add_btn.pack(anchor="w", pady=(0, 6))
        self.hashtag_frame = tk.Frame(self.main)
        self.hashtag_frame.pack(fill="x")
        self._refresh_hashtag_chips()

    def _refresh_hashtag_chips(self):
        if not hasattr(self, "hashtag_frame"):
            return
        suggestions = []
        if self.selected_category:
            suggestions = self.data.get("hashtag_suggestions", {}).get(
                self.selected_category["name"], [])
        chips = []
        for tag in suggestions:
            chips.append({
                "label": tag,
                "selected": tag in self.selected_hashtags,
                "command": lambda v=tag: self._toggle_hashtag(v),
            })
        for tag in self.custom_hashtags:
            if tag not in suggestions:
                chips.append({
                    "label": tag,
                    "selected": tag in self.selected_hashtags,
                    "command": lambda v=tag: self._toggle_hashtag(v),
                })
        self._flow_chips(self.hashtag_frame, chips)

    def _toggle_hashtag(self, value):
        if value in self.selected_hashtags:
            self.selected_hashtags.remove(value)
        else:
            self.selected_hashtags.append(value)
        self._refresh_hashtag_chips()

    def _add_custom_hashtag(self):
        value = simpledialog.askstring("Thêm hashtag",
                                       "Nhập hashtag (vd: #DaNang):")
        if value:
            value = value.strip().replace(" ", "")
            if value and not value.startswith("#"):
                value = "#" + value
            if value and value not in self.custom_hashtags:
                self.custom_hashtags.append(value)
            if value and value not in self.selected_hashtags:
                self.selected_hashtags.append(value)
            self._refresh_hashtag_chips()

    # ---------- địa điểm ----------

    def _build_location(self):
        self._section("Địa điểm")
        self.location_var = tk.StringVar()
        tk.Entry(self.main, textvariable=self.location_var).pack(fill="x")
        self._hint("Địa điểm được điền sẵn từ file danh-sach-video.md "
                   "(Gemini tra cứu). Sửa lại nếu cần.")

    # ---------- nút bấm + lưu ----------

    def _build_buttons(self):
        bar = tk.Frame(self, pady=10, padx=18)
        bar.pack(side="bottom", fill="x")
        labels = self.data.get("buttons", ["Lưu Nháp", "Tiếp tục"])
        draft_label = labels[0] if len(labels) > 0 else "Lưu Nháp"
        next_label = labels[1] if len(labels) > 1 else "Tiếp tục"
        tk.Button(bar, text=draft_label, font=("Segoe UI", 11),
                  padx=24, pady=8, cursor="hand2",
                  command=self._on_save_draft).pack(side="left")
        tk.Button(bar, text="Áp dụng cho tất cả video",
                  font=("Segoe UI", 11),
                  padx=24, pady=8, cursor="hand2",
                  command=self._on_apply_to_all).pack(side="left",
                                                       padx=(12, 0))
        tk.Button(bar, text=next_label, font=("Segoe UI", 11, "bold"),
                  bg=BLUE, fg="white", padx=24, pady=8, cursor="hand2",
                  command=self._on_continue).pack(side="right")

    def _collect(self):
        cat = self.selected_category
        details = []
        custom = []
        if cat:
            for d in cat["details"]:
                if d in self.selected_details:
                    details.append(d)
            for d in self.custom_details:
                if d in self.selected_details:
                    custom.append(d)
        return {
            "video": self.video_var.get(),
            "mo_ta": self._caption_text(),
            "danh_muc": cat["name"] if cat else "",
            "loai_chi_tiet": details,
            "loai_khac": custom,
            "gia_thue_tu": self.rent_price_var.get().strip(),
            "gia_thue_don_vi": self.rent_unit_var.get(),
            "trong_tu_ngay": self.available_var.get().strip(),
            "gia_tu": self.price_var.get().strip(),
            "duong_dan_dat_cho": self.booking_url_var.get().strip(),
            "giam_gia": self.discount_var.get(),
            "hashtag": list(self.selected_hashtags),
            "dia_diem": self.location_var.get().strip(),
        }

    def _load_saved(self):
        """Đọc lua-chon.json -> {ten_video: lựa chọn}.

        Tương thích file cũ (một dict lựa chọn duy nhất có khóa "video").
        """
        if not os.path.exists(OUTPUT_FILE):
            return {}
        try:
            with open(OUTPUT_FILE, encoding="utf-8") as f:
                data = json.load(f)
        except (json.JSONDecodeError, OSError):
            return {}
        if isinstance(data, dict) and "video" in data:
            return {data["video"]: data}
        if isinstance(data, dict):
            return data
        return {}

    def _save_all(self, choices):
        with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
            json.dump(choices, f, ensure_ascii=False, indent=2)

    def _save(self):
        """Lưu lựa chọn của video đang chọn, giữ nguyên các video khác."""
        choices = self._load_saved()
        entry = self._collect()
        choices[entry["video"]] = entry
        self._save_all(choices)

    def _load_video_choice(self, name):
        """Nạp danh mục + loại chi tiết đã lưu của một video lên giao diện."""
        saved = self._load_saved().get(name)
        if not saved or not saved.get("danh_muc"):
            return
        if saved["danh_muc"] not in self.cat_buttons:
            return
        self._select_category(saved["danh_muc"])
        custom = list(saved.get("loai_khac") or [])
        details = list(saved.get("loai_chi_tiet") or [])
        self.custom_details = custom
        self.selected_details = [
            d for d in details
            if d in self.selected_category["details"]
        ] + [d for d in custom if d not in details]
        self._refresh_detail_chips()

    def _on_apply_to_all(self):
        """Áp danh mục + loại chi tiết đang chọn cho mọi video chờ đăng."""
        if not self.selected_category:
            messagebox.showerror("Chưa chọn danh mục",
                                 "Vui lòng chọn một danh mục trước khi "
                                 "áp dụng cho tất cả video.")
            return
        if self.selected_category.get("detail_required") \
                and not self.selected_details:
            messagebox.showerror("Chưa chọn loại chi tiết",
                                 "Danh mục \"Nhà ở\" bắt buộc chọn ít nhất "
                                 "một loại chỗ ở.")
            return
        cat = self.selected_category
        details = [d for d in cat["details"] if d in self.selected_details]
        custom = [d for d in self.custom_details
                  if d in self.selected_details]
        choices = self._load_saved()
        for name in self.queue:
            entry = choices.get(name) or {"video": name}
            entry["video"] = name
            entry["danh_muc"] = cat["name"]
            entry["loai_chi_tiet"] = list(details)
            entry["loai_khac"] = list(custom)
            choices[name] = entry
        self._save_all(choices)
        detail_txt = ", ".join(details + custom) \
            or "(không chọn loại chi tiết)"
        messagebox.showinfo(
            "Đã áp dụng cho tất cả video",
            f"Đã áp dụng danh mục \"{cat['name']}\" + loại chi tiết "
            f"({detail_txt}) cho {len(self.queue)} video trong hàng đợi.\n"
            f"Đã lưu vào {OUTPUT_FILE}.")

    def _on_save_draft(self):
        self._save()
        messagebox.showinfo("Đã lưu nháp",
                            f"Đã lưu lựa chọn vào {OUTPUT_FILE}.")

    def _on_continue(self):
        if not self.selected_category:
            messagebox.showerror("Chưa chọn danh mục",
                                 "Vui lòng chọn một danh mục trước khi "
                                 "tiếp tục.")
            return
        if self.selected_category.get("detail_required") \
                and not self.selected_details:
            messagebox.showerror("Chưa chọn loại chi tiết",
                                 "Danh mục \"Nhà ở\" bắt buộc chọn ít nhất "
                                 "một loại chỗ ở.")
            return
        self._save()
        messagebox.showinfo("Đã lưu",
                            f"Đã lưu lựa chọn vào {OUTPUT_FILE}.\n"
                            "Sẵn sàng cho bước automation.")


def main():
    try:
        data = load_data()
    except FileNotFoundError:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("Thiếu dữ liệu",
                             f"Không tìm thấy file {DATA_FILE}.")
        return
    app = TripcToolUI(data, parse_queue(), parse_video_list())
    app.mainloop()


if __name__ == "__main__":
    main()
