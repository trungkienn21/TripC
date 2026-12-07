#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Module Gemini — tra cứu thông tin tiệm theo tên file video (Tool auto-upload Tripc).

Luồng:
  1. Quét thư mục MP4, lấy tên từng video (tên file = tên tiệm).
  2. Tra cứu địa chỉ thật trên Google Maps (qua Playwright chạy ẩn), sau đó
     gửi tên tiệm + địa chỉ đó cho Gemini API để viết mô tả tiếng Anh,
     khoảng giá và 4-5 hashtag tiếng Anh (nếu Google Maps không tìm thấy
     hoặc máy chưa cài Playwright thì tự dự phòng bằng Gemini).
  3. Ghi kết quả vào danh-sach-video.md, thêm tên video vào
     hang-doi-dang.md (nếu chưa có).

API key đọc từ gemini_key.txt (cùng thư mục, một dòng duy nhất).
Không hardcode key trong file này.

Chạy:
  python gemini.py                 # tra cứu mọi video chưa có thông tin
  python gemini.py ten-video.mp4   # tra cứu lại một video (bắt buộc)
"""

import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
KEY_FILE = os.path.join(BASE_DIR, "gemini_key.txt")
VIDEO_LIST_FILE = os.path.join(BASE_DIR, "danh-sach-video.md")
QUEUE_FILE = os.path.join(BASE_DIR, "hang-doi-dang.md")

# Thư mục chứa video: ưu tiên thư mục MP4 ngay cạnh script (máy của chủ
# nhân: K:\TripC\MP4), sau đó là biến môi trường, cuối cùng là đường dẫn
# mặc định đã chốt.
if os.path.isdir(os.path.join(BASE_DIR, "MP4")):
    MP4_DIR = os.path.join(BASE_DIR, "MP4")
elif os.environ.get("TRIPC_MP4_DIR"):
    MP4_DIR = os.environ["TRIPC_MP4_DIR"]
else:
    MP4_DIR = r"K:\Tripc\MP4"

# Model chính quá tải (503) thì tự thử lại rồi đổi sang model khác.
# Model không còn dùng được (404, vd gemini-2.5-flash đã ngừng với người
# dùng mới từ 12/2026) thì bỏ qua, đổi sang model khác. Danh sách theo
# Google (12/2026): gemini-3.8-flash và gemini-3.5-flash-lite là 2 model
# Flash ổn định, đều có gói miễn phí.
MODELS = ["gemini-3.5-flash-lite", "gemini-flash-latest", "gemini-3.8-flash"]
RETRY_DELAYS = [2, 5]  # giây, chờ giữa các lần thử lại cùng một model


def _api_url(model):
    return ("https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent")

PROMPT_TEMPLATE = """You are helping fill in details for a travel video post on Tripc.vn.
The video file is named after a shop, restaurant, cafe or place: "{shop}".
Use your knowledge to identify this exact place.

If you cannot identify the place with reasonable confidence, reply with
exactly this JSON and nothing else:
{{"found": false}}

If you can identify it, reply ONLY with a JSON object (no markdown fences,
no extra text) with these keys:
{{
  "found": true,
  "shop_name": "Full shop name - short tagline (e.g. YAM - ChiangMai in DaLat - Thai Restaurant)",
  "address": "Full address in Vietnamese, without diacritics (e.g. 286 Duong Hai Ba Trung, Da Lat, Lam Dong, Viet Nam)",
  "price_range": "Price range in VND, e.g. VND 49,000-399,000/person (menu price range). Empty string if unknown.",
  "description": "2-3 sentences in English about the place: atmosphere, cuisine or specialties.",
  "hashtags": ["#Tag1", "#Tag2", "#Tag3", "#Tag4", "#Tag5"]
}}
Rules: 4-5 short English hashtags, no spaces inside a hashtag. Never invent
an address; if unsure about the address, set "found" to false.
Write the description only in English. Write the address in Vietnamese
without any diacritics or accented letters (ASCII/no dấu).
Address rule (important): the address MUST include a street number (house
number), e.g. "286 Hai Ba Trung Street, Da Lat". If you cannot find an
address with a street number, set "found" to false — never return a vague
area-level address without a street number (e.g. only ward/commune names).
"""

PROMPT_WITH_MAPS_TEMPLATE = """You are helping fill in details for a travel video post on Tripc.vn.
The video file is named "{shop}".
Google Maps found this exact place:
- Place name: "{maps_name}"
- Verified address: "{maps_address}"

Reply ONLY with a JSON object (no markdown fences, no extra text) with these keys:
{{
  "found": true,
  "shop_name": "Full shop name - short tagline (e.g. YAM - ChiangMai in DaLat - Thai Restaurant)",
  "address": "{maps_address}",
  "price_range": "Price range in VND, e.g. VND 49,000-399,000/person (menu price range). Empty string if unknown.",
  "description": "2-3 sentences in English about the place: atmosphere, cuisine or specialties.",
  "hashtags": ["#Tag1", "#Tag2", "#Tag3", "#Tag4", "#Tag5"]
}}
Rules:
- Keep the verified address accurate (do not invent or change the street number or street name).
- Write the address in Vietnamese without diacritics (ASCII/no dấu). The verified address may
  already be normalized below; do not restore accents.
- Write the description only in English.
- 4-5 short English hashtags, no spaces inside a hashtag.
"""

EMPTY = "(chưa có)"


def normalize_address(address):
    """Chuyen dia chi sang tieng Viet khong dau, giu so nha va ten duong."""
    text = unicodedata.normalize("NFD", address or "")
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    text = text.replace("Đ", "D").replace("đ", "d")

    replacements = (
        (r"\bStreet\b", "Duong"),
        (r"\bRoad\b", "Duong"),
        (r"\bWard\b", "Phuong"),
        (r"\bDistrict\b", "Huyen"),
        (r"\bCity\b", "Thanh pho"),
        (r"\bProvince\b", "Tinh"),
        (r"\bCommune\b", "Xa"),
        (r"\bVietnam\b", "Viet Nam"),
    )
    for pattern, replacement in replacements:
        text = re.sub(pattern, replacement, text, flags=re.I)
    return re.sub(r"\s+", " ", text).strip()


# ---------- tra địa chỉ từ Google Maps ----------

class MapsLookup:
    """Tra cứu địa chỉ thật trên Google Maps bằng Playwright (chạy ẩn)."""

    def __init__(self):
        self._pw = None
        self._browser = None
        self._context = None
        self._page = None
        self.available = True

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()

    def _ensure_page(self):
        if self._page is not None and not self._page.is_closed():
            return self._page
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.available = False
            return None
        try:
            self._pw = sync_playwright().start()
            launch_args = [
                "--disable-blink-features=AutomationControlled",
                "--lang=vi-VN",
            ]
            for kwargs in (
                {"channel": "chrome", "headless": True, "args": launch_args},
                {"headless": True, "args": launch_args},
            ):
                try:
                    self._browser = self._pw.chromium.launch(**kwargs)
                    break
                except Exception:
                    continue
            if self._browser is None:
                self.available = False
                self.close()
                return None
            self._context = self._browser.new_context(
                locale="vi-VN",
                viewport={"width": 1280, "height": 900},
            )
            self._page = self._context.new_page()
            return self._page
        except Exception:
            self.available = False
            self.close()
            return None

    def close(self):
        for obj in (self._context, self._browser, self._pw):
            if obj is not None:
                try:
                    obj.close() if hasattr(obj, "close") else obj.stop()
                except Exception:
                    pass
        self._page = None
        self._context = None
        self._browser = None
        self._pw = None

    @staticmethod
    def _dismiss_consent(page):
        for text in ("Accept all", "Reject all", "I agree", "Tôi đồng ý"):
            try:
                btn = page.get_by_role("button", name=text).first
                if btn.count() > 0 and btn.is_visible():
                    btn.click()
                    page.wait_for_timeout(800)
                    return
            except Exception:
                continue

    @staticmethod
    def _extract_place(page):
        addr_btn = page.locator("button[data-item-id='address']").first
        if addr_btn.count() == 0 or not addr_btn.is_visible():
            return None
        address = ""
        try:
            inner = addr_btn.locator(".Io6YTe").first
            if inner.count() > 0:
                address = (inner.inner_text() or "").strip()
        except Exception:
            pass
        if not address:
            try:
                aria = addr_btn.get_attribute("aria-label") or ""
                address = re.sub(r"^(Address|Địa chỉ)\s*:\s*", "", aria,
                                 flags=re.I).strip()
            except Exception:
                pass
        if not address:
            return None
        address = normalize_address(address)

        name = ""
        for sel in ("h1.DUwDvf", "div[role='main'] h1"):
            try:
                h1 = page.locator(sel).first
                if h1.count() > 0 and h1.is_visible():
                    name = (h1.inner_text() or "").strip()
                    if name:
                        break
            except Exception:
                continue
        return {"name": name, "address": address}

    def lookup(self, shop_name):
        """Tìm tên quán trên Google Maps, trả về {'name', 'address'} hoặc None."""
        if not self.available:
            return None
        page = self._ensure_page()
        if page is None:
            return None

        url = ("https://www.google.com/maps/search/"
               f"{urllib.parse.quote_plus(shop_name)}?hl=vi")
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=20000)
        except Exception:
            return None

        deadline = time.time() + 12.0
        clicked_first = False
        while time.time() < deadline:
            self._dismiss_consent(page)
            place = self._extract_place(page)
            if place:
                return place
            if not clicked_first:
                for sel in ("a.hfpxzc", "[role='feed'] a[href*='/maps/place/']"):
                    try:
                        first_res = page.locator(sel).first
                        if first_res.count() > 0 and first_res.is_visible():
                            first_res.click()
                            clicked_first = True
                            page.wait_for_timeout(1200)
                            break
                    except Exception:
                        continue
            try:
                no_res = page.get_by_text(
                    re.compile(r"can't find|no results found|không tìm thấy", re.I)
                ).first
                if no_res.count() > 0 and no_res.is_visible():
                    return None
            except Exception:
                pass
            page.wait_for_timeout(500)
        return self._extract_place(page)


# ---------- đọc key ----------

def load_key():
    """Đọc API key từ gemini_key.txt (một dòng duy nhất)."""
    if not os.path.exists(KEY_FILE):
        raise RuntimeError(
            "Chưa có file gemini_key.txt. Tạo file này trong cùng thư mục "
            "với gemini.py rồi dán API key Gemini vào (một dòng duy nhất).")
    with open(KEY_FILE, encoding="utf-8") as f:
        key = f.read().strip()
    if not key:
        raise RuntimeError(
            "File gemini_key.txt đang trống. Dán API key Gemini vào file "
            "(một dòng duy nhất).")
    return key


# ---------- gọi Gemini ----------

def _request_once(api_key, model, body):
    """Một lần gọi API.

    Trả về (payload, None) khi thành công, (None, "retry") khi model quá
    tải (503/429) để gọi lại, (None, "next") khi model không còn dùng
    được (404) để đổi sang model khác. Lỗi khác thì báo thẳng.
    """
    req = urllib.request.Request(
        _api_url(model),
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "X-goog-api-key": api_key},
        method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.load(resp), None
    except urllib.error.HTTPError as e:
        if e.code in (503, 429):
            return None, "retry"
        if e.code == 404:
            return None, "next"
        if e.code == 400:
            raise RuntimeError(
                "Gemini báo lỗi 400 — API key có thể sai hoặc hết hạn. "
                "Kiểm tra lại gemini_key.txt.")
        detail = e.read().decode("utf-8", "replace")[:200]
        raise RuntimeError(f"Gemini báo lỗi HTTP {e.code}: {detail}")
    except urllib.error.URLError as e:
        raise RuntimeError(f"Không gọi được Gemini API: {e.reason}")


def call_gemini(api_key, shop_name, maps_info=None):
    """Tra cứu một tiệm, trả về dict JSON của Gemini.

    Nếu đã có địa chỉ từ Google Maps (maps_info), gửi kèm cho Gemini chỉ
    để viết mô tả, giá và hashtag. Model chính quá tải thì thử lại rồi
    đổi sang model khác.
    """
    if maps_info and maps_info.get("address"):
        prompt = PROMPT_WITH_MAPS_TEMPLATE.format(
            shop=shop_name,
            maps_name=maps_info.get("name") or shop_name,
            maps_address=maps_info["address"],
        )
    else:
        prompt = PROMPT_TEMPLATE.format(shop=shop_name)
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0.2,
        },
    }
    payload = None
    for model in MODELS:
        model_done = False
        for attempt in range(len(RETRY_DELAYS) + 1):
            if attempt > 0:
                delay = RETRY_DELAYS[attempt - 1]
                print(f"  ... model {model} quá tải, thử lại sau {delay}s ...")
                time.sleep(delay)
            payload, err = _request_once(api_key, model, body)
            if payload is not None:
                model_done = True
                break
            if err == "next":
                print(f"  ... model {model} không còn dùng được, "
                      "đổi sang model khác ...")
                break
            if attempt == len(RETRY_DELAYS):
                print(f"  ... model {model} vẫn quá tải, đổi sang model khác ...")
        if model_done:
            break
    if payload is None:
        raise RuntimeError(
            "Gemini không tra cứu được (model quá tải hoặc không còn dùng "
            "được), chạy lại sau vài phút.")
    try:
        text = payload["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError, TypeError):
        raise RuntimeError("Gemini trả về kết quả không đọc được.")
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        raise RuntimeError(
            "Gemini trả về nội dung không phải JSON, bỏ qua video này.")


# ---------- trích giá thấp nhất ----------

def extract_lowest_price(text):
    """Lấy số tiền thấp nhất trong khoảng giá, vd 'VND 49,000-399,000'
    -> '49000'. Không có giá thì trả về ''."""
    numbers = []
    for raw in re.findall(r"\d{1,3}(?:,\d{3})+", text or ""):
        try:
            numbers.append(int(raw.replace(",", "")))
        except ValueError:
            continue
    return str(min(numbers)) if numbers else ""


def format_mo_ta(info):
    """Gộp kết quả Gemini thành một dòng mô tả theo form đã chốt."""
    parts = [info.get("shop_name", "").strip()]
    address = normalize_address(info.get("address", "").strip())
    if address:
        parts.append(f"📍 Address: {address}.")
    price = info.get("price_range", "").strip()
    if price:
        parts.append(f"💰 Price range: {price}.")
    desc = info.get("description", "").strip()
    if desc:
        parts.append(f"🍲 Description: {desc}")
    return " ".join(p for p in parts if p)


# ---------- đọc / ghi danh-sach-video.md ----------

def parse_video_list():
    """Đọc danh-sach-video.md -> {ten_file: {dia_diem, mo_ta, hashtag[], gia_tu}}.

    Giữ đúng định dạng file hiện có (mục '## ten-file', các dòng '- ...').
    """
    result = {}
    order = []
    if not os.path.exists(VIDEO_LIST_FILE):
        return result, order
    current = None
    with open(VIDEO_LIST_FILE, encoding="utf-8") as f:
        for raw in f:
            line = raw.strip()
            if line.startswith("## "):
                current = line[3:].strip()
                result[current] = {"dia_diem": "", "mo_ta": "",
                                   "hashtag": [], "gia_tu": ""}
                order.append(current)
            elif current and line.startswith("- "):
                body = line[2:].strip()
                if body.startswith("Địa điểm:"):
                    result[current]["dia_diem"] = body[len("Địa điểm:"):].strip()
                elif body.startswith("Mô tả:"):
                    result[current]["mo_ta"] = body[len("Mô tả:"):].strip()
                elif body.startswith("Hashtag:"):
                    tags = body[len("Hashtag:"):].strip()
                    if tags and tags != EMPTY:
                        result[current]["hashtag"] = [
                            t for t in re.split(r"[,\s]+", tags) if t]
                elif body.startswith("Giá từ:"):
                    result[current]["gia_tu"] = body[len("Giá từ:"):].strip()
    return result, order


def write_video_list(entries, order):
    """Ghi lại danh-sach-video.md, giữ nguyên phần đầu file và thứ tự mục."""
    header = []
    if os.path.exists(VIDEO_LIST_FILE):
        with open(VIDEO_LIST_FILE, encoding="utf-8") as f:
            for raw in f:
                if raw.strip().startswith("## "):
                    break
                header.append(raw.rstrip("\n"))
    if not header:
        header = ["# Danh sách video — Tool auto-upload Tripc", ""]
    lines = header
    for name in order:
        e = entries[name]
        lines.append("")
        lines.append(f"## {name}")
        lines.append("")
        lines.append(f"- Địa điểm: {e['dia_diem'] or EMPTY}")
        lines.append(f"- Mô tả: {e['mo_ta'] or EMPTY}")
        tags = ", ".join(e["hashtag"])
        lines.append(f"- Hashtag: {tags or EMPTY}")
        if e.get("gia_tu"):
            lines.append(f"- Giá từ: {e['gia_tu']}")
    with open(VIDEO_LIST_FILE, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def has_house_number(address):
    """Địa chỉ có số nhà không — cần để chọn được trên bản đồ Tripc.

    Địa chỉ chỉ có tên phường/xã (vd 'Phu Thinh, Phu Son, Lam Ha') thì
    không có số nào, Tripc sẽ không tìm ra để chọn.
    """
    return re.search(r"\d+", address or "") is not None


def clear_address(name):
    """Xóa địa điểm + mô tả của video (giữ hashtag/giá), để điền tay."""
    entries, order = parse_video_list()
    if name in entries:
        entries[name]["dia_diem"] = ""
        entries[name]["mo_ta"] = ""
        write_video_list(entries, order)


def update_video_entry(name, info):
    """Ghi kết quả Gemini của một video vào danh-sach-video.md."""
    entries, order = parse_video_list()
    if name not in entries:
        entries[name] = {"dia_diem": "", "mo_ta": "", "hashtag": [],
                         "gia_tu": ""}
        order.append(name)
    entry = entries[name]
    entry["dia_diem"] = normalize_address(info.get("address", "").strip())
    entry["mo_ta"] = format_mo_ta(info)
    tags = [t if t.startswith("#") else "#" + t
            for t in (info.get("hashtags") or [])]
    entry["hashtag"] = tags[:5]
    entry["gia_tu"] = extract_lowest_price(info.get("price_range", ""))
    write_video_list(entries, order)


def ensure_video_entry(name):
    """Tạo mục trống cho video chưa có trong danh-sach-video.md."""
    entries, order = parse_video_list()
    if name not in entries:
        entries[name] = {"dia_diem": "", "mo_ta": "", "hashtag": [],
                         "gia_tu": ""}
        order.append(name)
        write_video_list(entries, order)


# ---------- hàng đợi ----------

def ensure_in_queue(name):
    """Thêm tên video vào hang-doi-dang.md nếu chưa có."""
    if not os.path.exists(QUEUE_FILE):
        with open(QUEUE_FILE, "w", encoding="utf-8") as f:
            f.write("# Hàng đợi đăng — Tool auto-upload Tripc\n\n"
                    "## Video chờ đăng\n\n")
    with open(QUEUE_FILE, encoding="utf-8") as f:
        content = f.read()
    if name in content:
        return False
    lines = content.split("\n")
    for i, line in enumerate(lines):
        if line.strip().startswith("## Video chờ đăng"):
            lines.insert(i + 1, "")
            lines.insert(i + 2, f"- {name}")
            break
    else:
        lines.append("")
        lines.append("## Video chờ đăng")
        lines.append("")
        lines.append(f"- {name}")
    with open(QUEUE_FILE, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return True


# ---------- quét MP4 ----------

def scan_mp4():
    """Liệt kê các file .mp4 trong thư mục MP4."""
    if not os.path.isdir(MP4_DIR):
        raise RuntimeError(
            f"Không tìm thấy thư mục video: {MP4_DIR}. "
            "Đặt biến môi trường TRIPC_MP4_DIR hoặc để thư mục MP4 "
            "cạnh file gemini.py.")
    return sorted(n for n in os.listdir(MP4_DIR)
                  if n.lower().endswith(".mp4"))


def has_info(name):
    """Video đã có đủ địa điểm (có số nhà) + mô tả trong
    danh-sach-video.md chưa."""
    entries, _ = parse_video_list()
    e = entries.get(name)
    if not e:
        return False
    return (has_house_number(e.get("dia_diem"))
            and e.get("mo_ta") not in ("", EMPTY))


# ---------- chạy chính ----------

def process_one(api_key, name, force=False, maps_lookup=None):
    """Tra cứu một video. Trả về (ok, message)."""
    if not force and has_info(name):
        return True, f"Bỏ qua {name} (đã có đủ thông tin)"
    shop = os.path.splitext(name)[0]

    maps_info = None
    if maps_lookup is not None:
        print(f"  ... đang tra địa chỉ trên Google Maps: {shop} ...")
        maps_info = maps_lookup.lookup(shop)
        if maps_info and maps_info.get("address"):
            label = maps_info.get("name") or shop
            print(f"  ... Google Maps: {label} | {maps_info['address']}")
        else:
            print("  ... Google Maps không tìm thấy địa chỉ, thử hỏi Gemini ...")

    info = call_gemini(api_key, shop, maps_info=maps_info)
    if info.get("address"):
        info["address"] = normalize_address(info["address"])
    if maps_info and maps_info.get("address"):
        info["found"] = True
        info["address"] = normalize_address(maps_info["address"])
    elif not info.get("found", True):
        ensure_video_entry(name)
        ensure_in_queue(name)
        return True, (f"Không tìm thấy tiệm '{shop}' — đã thêm video vào "
                      "hàng đợi, điền tay địa điểm/mô tả trong giao diện")
    elif not has_house_number(info.get("address", "")):
        clear_address(name)
        ensure_video_entry(name)
        ensure_in_queue(name)
        return True, (f"Địa chỉ của '{shop}' không có số nhà — đã bỏ qua, "
                      "điền tay địa chỉ trong giao diện")

    update_video_entry(name, info)
    ensure_in_queue(name)
    address = info.get("address", "").strip()
    price = extract_lowest_price(info.get("price_range", ""))
    extra = f" | Giá từ: {price} VND" if price else ""
    note = "" if has_house_number(address) else " (lưu ý: chưa thấy số nhà)"
    return True, f"Xong {name}: {address}{extra}{note}"


def main(argv):
    try:
        api_key = load_key()
    except RuntimeError as e:
        print(f"[LỖI] {e}")
        return 1
    if len(argv) > 1:
        targets = [a for a in argv[1:] if a.lower().endswith(".mp4")]
        force = True
    else:
        try:
            targets = scan_mp4()
        except RuntimeError as e:
            print(f"[LỖI] {e}")
            return 1
        force = False
    if not targets:
        print("Không có video .mp4 nào để tra cứu.")
        return 0
    print(f"Tra cứu {len(targets)} video (Google Maps lấy địa chỉ + Gemini viết mô tả)...")
    failed = 0
    with MapsLookup() as maps_lookup:
        for name in targets:
            try:
                ok, msg = process_one(api_key, name, force=force,
                                      maps_lookup=maps_lookup)
                print(f"[{'OK' if ok else 'LỖI'}] {msg}")
                if not ok:
                    failed += 1
            except RuntimeError as e:
                failed += 1
                print(f"[LỖI] {name}: {e}")
    print(f"Hoàn tất: {len(targets) - failed}/{len(targets)} video xong.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
