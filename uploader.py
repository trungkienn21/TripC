#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Module automation — tự động đăng video lên Tripc.vn (Tool auto-upload Tripc).

Luồng (đã kiểm chứng tay ngày 2026-12-03):
  1. Mở Chrome của chủ nhân (profile đã đăng nhập, khỏi login lại),
     vào https://tripc.vn/tripc-select/create
  2. Bước 1: tham gia chiến dịch "Giới thiệu và nhận thưởng" -> màn hình
     camera -> gắn file video vào ô input file ẩn
  3. Bước 2/4 Gắn Vị trí: nhập địa chỉ vào ô tìm kiếm, chọn kết quả trên cùng
  4. Bước 3/4 Thêm Chi tiết: mô tả, danh mục, loại chi tiết, giá từ,
     đường dẫn, giảm giá, hashtag
  5. Bước 4/4 Chia Sẻ & Kiếm Tiền: kiểm tra xem trước, giữ toggle
     "Đề xuất địa điểm này" bật, KHÔNG chia sẻ sang Instagram/TikTok/
     Facebook, bấm "Đăng & Kiếm Tcent"
  6. Đăng xong: xóa tên video khỏi hang-doi-dang.md, lấy video tiếp theo.

Dữ liệu lấy từ lua-chon.json (lựa chọn của chủ nhân ở giao diện) và
danh-sach-video.md (địa điểm/mô tả/hashtag/giá do Gemini tra cứu).
Video nào chưa có lựa chọn trong lua-chon.json thì bỏ qua, không đăng bừa.

Cài đặt (máy Windows của chủ nhân, chạy một lần):
  pip install playwright

Chạy:
  python uploader.py              # đăng hết video trong hàng đợi
  python uploader.py --one        # chỉ đăng video đầu tiên
  python uploader.py --dry-run    # đi hết bước 1-3, dừng trước nút Đăng
  python uploader.py --video ten-video.mp4   # chỉ đăng một video cụ thể
  python uploader.py --login      # mở Chrome thuần (không gắn tool) để đăng nhập
                                  # Tripc/Google khi đăng nhập lần đầu bị chặn

Lưu ý: tool tự tạo và dùng một profile trình duyệt riêng cho Tripc
(~/.tripc-chrome-profile trên từng máy) nên:
  - Không bị Chrome 136+ chặn cổng gỡ lỗi trên thư mục User Data mặc định.
  - Không cần tắt Chrome cá nhân đang mở, không cần truyền --profile hay --close-chrome.
  - Dùng được trên nhiều thiết bị (Windows/macOS/Linux); nếu máy chưa cài
    Google Chrome sẽ tự dùng Chromium của Playwright (playwright install chromium).
  - Lần đầu chạy trên máy mới, chỉ cần đăng nhập Tripc 1 lần trên cửa sổ mở ra.
"""

import json
import os
import re
import shutil
import sys
import time

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
QUEUE_FILE = os.path.join(BASE_DIR, "hang-doi-dang.md")
VIDEO_LIST_FILE = os.path.join(BASE_DIR, "danh-sach-video.md")
CHOICES_FILE = os.path.join(BASE_DIR, "lua-chon.json")

# Thư mục chứa video: ưu tiên thư mục MP4 ngay cạnh script.
if os.path.isdir(os.path.join(BASE_DIR, "MP4")):
    MP4_DIR = os.path.join(BASE_DIR, "MP4")
elif os.environ.get("TRIPC_MP4_DIR"):
    MP4_DIR = os.environ["TRIPC_MP4_DIR"]
else:
    MP4_DIR = r"K:\Tripc\MP4"

CREATE_URL = "https://tripc.vn/tripc-select/create"
PAUSE_BETWEEN_VIDEOS = 7  # giây nghỉ giữa 2 video
MAX_CONSECUTIVE_FAILURES = 3

EMPTY = "(chưa có)"


# ---------- đọc dữ liệu ----------

def parse_queue():
    """Đọc hang-doi-dang.md -> [ten video theo thứ tự]."""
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


def remove_from_queue(name):
    """Xóa tên video khỏi hang-doi-dang.md sau khi đăng xong."""
    if not os.path.exists(QUEUE_FILE):
        return
    with open(QUEUE_FILE, encoding="utf-8") as f:
        lines = f.read().split("\n")
    lines = [ln for ln in lines if ln.strip() != f"- {name}"]
    with open(QUEUE_FILE, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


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
                    if tags and tags != EMPTY:
                        result[current]["hashtag"] = [
                            t for t in re.split(r"[,\s]+", tags) if t]
                elif body.startswith("Giá từ:"):
                    result[current]["gia_tu"] = body[len("Giá từ:"):].strip()
    return result


def load_choices():
    """Đọc lua-chon.json -> {ten_video: lựa chọn}.

    Tương thích file cũ (một dict lựa chọn duy nhất có khóa "video").
    """
    if not os.path.exists(CHOICES_FILE):
        return {}
    with open(CHOICES_FILE, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict) and "video" in data:
        return {data["video"]: data}
    if isinstance(data, dict):
        return data
    return {}


def merge_job(name, choices, video_info):
    """Gộp lựa chọn giao diện + thông tin Gemini thành một job đăng video.

    Ưu tiên lua-chon.json (chủ nhân đã chốt ở giao diện); thiếu gì thì lấy
    từ danh-sach-video.md. Trả về None nếu thiếu danh mục (không đăng bừa).
    """
    choice = choices.get(name) or {}
    info = video_info.get(name) or {}
    dia_diem = (choice.get("dia_diem") or "").strip() \
        or (info.get("dia_diem") or "").strip()
    mo_ta = (choice.get("mo_ta") or "").strip() \
        or (info.get("mo_ta") or "").strip()
    hashtag = list(choice.get("hashtag") or []) \
        or list(info.get("hashtag") or [])
    gia_tu = (choice.get("gia_tu") or "").strip() \
        or (info.get("gia_tu") or "").strip()
    danh_muc = (choice.get("danh_muc") or "").strip()
    if not danh_muc:
        return None
    return {
        "video": name,
        "video_path": os.path.join(MP4_DIR, name),
        "dia_diem": "" if dia_diem == EMPTY else dia_diem,
        "mo_ta": "" if mo_ta == EMPTY else mo_ta,
        "danh_muc": danh_muc,
        "loai_chi_tiet": list(choice.get("loai_chi_tiet") or []),
        "loai_khac": list(choice.get("loai_khac") or []),
        "gia_tu": "" if gia_tu == EMPTY else gia_tu,
        "duong_dan_dat_cho": (choice.get("duong_dan_dat_cho") or "").strip(),
        "giam_gia": bool(choice.get("giam_gia")),
        "hashtag": hashtag,
    }


# ---------- Trình duyệt & profile riêng ----------

def find_chrome_profile():
    """Trả về thư mục profile riêng của tool (tách khỏi User Data mặc định).

    Ưu tiên biến môi trường TRIPC_CHROME_PROFILE; mặc định dùng
    ~/.tripc-chrome-profile trên từng máy để tránh lỗi Chrome 136+ và
    không xung đột với Chrome cá nhân đang mở.
    """
    if os.environ.get("TRIPC_CHROME_PROFILE"):
        profile = os.path.expanduser(os.environ["TRIPC_CHROME_PROFILE"])
    else:
        profile = os.path.join(os.path.expanduser("~"), ".tripc-chrome-profile")
    os.makedirs(profile, exist_ok=True)
    return profile


def find_chrome_exe():
    """Tìm đường dẫn Google Chrome trên Windows / macOS / Linux."""
    env_exe = os.environ.get("TRIPC_CHROME_EXE")
    if env_exe and os.path.isfile(env_exe):
        return env_exe

    candidates = []
    if os.name == "nt":
        for base in (
            os.environ.get("PROGRAMFILES", r"C:\Program Files"),
            os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"),
            os.environ.get("LOCALAPPDATA", ""),
        ):
            if base:
                candidates.append(
                    os.path.join(base, "Google", "Chrome", "Application",
                                 "chrome.exe")
                )
    elif sys.platform == "darwin":
        candidates.extend([
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            os.path.expanduser(
                "~/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
            ),
        ])
    else:
        candidates.extend([
            "/usr/bin/google-chrome",
            "/usr/bin/google-chrome-stable",
            "/usr/bin/chromium",
            "/usr/bin/chromium-browser",
        ])

    for path in candidates:
        if os.path.isfile(path):
            return path

    for name in ("google-chrome", "chrome", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    return None


def _cdp_is_up(port=9222):
    """Cổng gỡ lỗi CDP đã mở chưa."""
    try:
        import urllib.request
        with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/json/version",
                timeout=2) as resp:
            return resp.status == 200
    except Exception:
        return False


def open_browser(playwright, profile_arg=None):
    """Mở trình duyệt với profile riêng của tool, trả về (browser, page).

    1. Nếu người dùng đã tự mở trình duyệt với cổng CDP 9222 -> gắn vào luôn.
    2. Mở bằng Google Chrome hệ thống (channel='chrome' hoặc executable_path)
       với thư mục profile riêng (~/.tripc-chrome-profile).
    3. Nếu máy chưa cài Chrome -> fallback sang Chromium của Playwright.
    """
    if profile_arg:
        print(f"  ... (lưu ý) tool dùng profile riêng tại "
              f"{find_chrome_profile()}, không cần --profile '{profile_arg}'.",
              flush=True)

    if _cdp_is_up(9222):
        print("  ... phát hiện cổng gỡ lỗi 9222 đang mở — gắn vào Chrome ...",
              flush=True)
        try:
            browser = playwright.chromium.connect_over_cdp(
                "http://localhost:9222", timeout=5000)
            context = browser.contexts[0]
            page = context.new_page()
            return browser, page
        except Exception:
            pass

    profile = find_chrome_profile()
    launch_opts = {
        "headless": False,
        "locale": "vi-VN",
        "args": [
            "--start-maximized",
            "--lang=vi",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-blink-features=AutomationControlled",
        ],
        "ignore_default_args": ["--enable-automation"],
        "no_viewport": True,
        "timeout": 30000,
    }

    attempts = [("Google Chrome", {"channel": "chrome"})]
    exe = find_chrome_exe()
    if exe:
        attempts.append((f"Chrome ({exe})", {"executable_path": exe}))
    attempts.append(("Chromium (Playwright)", {}))

    errors = []
    print(f"  ... đang mở trình duyệt (profile: {profile}) ...", flush=True)
    for label, extra in attempts:
        try:
            context = playwright.chromium.launch_persistent_context(
                profile, **launch_opts, **extra
            )
            page = context.pages[0] if context.pages else context.new_page()
            try:
                page.bring_to_front()
            except Exception:
                pass
            _install_notice_handler(page)
            print(f"  ... đã mở {label}.", flush=True)
            return context, page
        except Exception as e:
            first_line = str(e).splitlines()[0][:180] if str(e) else repr(e)
            errors.append(f"{label}: {first_line}")

    detail = "\n  - ".join(errors)
    raise RuntimeError(
        "Không mở được trình duyệt với profile riêng.\n"
        f"Chi tiết:\n  - {detail}\n"
        "Gợi ý: Nếu có cửa sổ trình duyệt của tool đang mở từ lần chạy trước, "
        "hãy đóng nó rồi chạy lại. Nếu máy chưa cài Chrome, chạy:\n"
        "  playwright install chromium"
    )


NOTICE_BTN_RE = re.compile(r"^(i understand|tôi đã hiểu|đã hiểu)$", re.I)


def _install_notice_handler(page):
    """Tự động bấm nút 'I UNDERSTAND' / 'Tôi đã hiểu' nếu popup Notice che trang."""
    try:
        locator = page.get_by_role("button", name=NOTICE_BTN_RE)
        page.add_locator_handler(locator, lambda el: el.click())
    except Exception:
        pass


def _dismiss_notice(page, timeout=1200):
    """Bấm tắt popup Notice ('I UNDERSTAND' / 'Tôi đã hiểu') nếu đang hiện."""
    btn = page.get_by_role("button", name=NOTICE_BTN_RE).first
    try:
        btn.wait_for(state="visible", timeout=timeout)
    except Exception:
        return False
    try:
        btn.click()
    except Exception:
        # Có thể add_locator_handler đã bấm giúp ngay trước đó.
        if btn.count() > 0:
            return False
    print("  ... đã tự bấm 'I UNDERSTAND' (Notice).", flush=True)
    page.wait_for_timeout(500)
    return True


def _create_page_ready(page):
    """Kiểm tra trang tạo video Tripc đã sẵn sàng (đã đăng nhập) chưa."""
    if "tripc-select/create" not in (page.url or ""):
        return False
    try:
        if page.locator("input[type=file]").count() > 0:
            return True
    except Exception:
        pass
    for text in ("Join this campaign", "Tham gia chiến dịch này",
                 "Tham gia chiến dịch"):
        try:
            el = page.get_by_role("button", name=text, exact=True)
            if el.count() > 0 and el.first.is_visible():
                return True
        except Exception:
            continue
    return False


def _on_create_campaign_loading(page):
    """Đang ở trang create và đang tải danh sách chiến dịch (đã đăng nhập)."""
    if "tripc-select/create" not in (page.url or ""):
        return False
    for text in ("Choose a campaign to join", "Chọn chiến dịch"):
        try:
            if page.get_by_text(text).count() > 0:
                return True
        except Exception:
            pass
    return False


def ensure_logged_in(page, wait_seconds=300):
    """Mở trang tạo video; nếu chưa đăng nhập thì chờ chủ nhân đăng nhập tay."""
    print("  ... kiểm tra phiên đăng nhập Tripc ...", flush=True)
    page.goto(CREATE_URL, wait_until="domcontentloaded")
    page.wait_for_timeout(2000)
    _dismiss_notice(page, timeout=2000)
    if _create_page_ready(page):
        print("  ... đã đăng nhập Tripc.", flush=True)
        return
    if _on_create_campaign_loading(page):
        # Đã vào trang create (spinner đang load campaign) -> chờ load xong tới 15s.
        for _ in range(15):
            _dismiss_notice(page, timeout=400)
            if _create_page_ready(page):
                print("  ... đã đăng nhập Tripc.", flush=True)
                return
            page.wait_for_timeout(1000)

    print("  [CHỜ ĐĂNG NHẬP] Chưa thấy phiên đăng nhập Tripc trong profile riêng.")
    print("  Vui lòng đăng nhập Tripc trên cửa sổ trình duyệt vừa mở.")
    print("  (Nếu đăng nhập Google báo 'Trình duyệt không an toàn', đóng cửa sổ")
    print("   này rồi chạy:  python uploader.py --login  để đăng nhập trước.)")
    print(f"  Sau khi đăng nhập xong, tool sẽ tự tiếp tục "
          f"(chờ tối đa {wait_seconds // 60} phút)...", flush=True)

    deadline = time.time() + wait_seconds
    saw_auth_page = False
    tried_redirect = False
    while time.time() < deadline:
        if page.is_closed():
            raise RuntimeError("Cửa sổ trình duyệt đã bị đóng trước khi đăng nhập xong.")
        _dismiss_notice(page, timeout=400)
        if _create_page_ready(page):
            print("  ... đã đăng nhập Tripc thành công!", flush=True)
            return

        url = (page.url or "").lower()
        if any(k in url for k in ("login", "signin", "sign-in", "auth",
                                  "oauth", "accounts.google")):
            saw_auth_page = True
        elif saw_auth_page and not tried_redirect and "tripc.vn" in url:
            # Đã rời trang đăng nhập về lại tripc.vn (vd trang chủ) -> thử vào lại trang tạo.
            tried_redirect = True
            try:
                page.goto(CREATE_URL, wait_until="domcontentloaded")
            except Exception:
                pass
        page.wait_for_timeout(2000)

    raise RuntimeError("Hết thời gian chờ đăng nhập Tripc.")


# ---------- các bước đăng ----------

def _click_text(page, texts, role="button", timeout=10000):
    """Bấm nút theo chữ hiển thị, kiểm tra song song các chữ trong danh sách.

    Trả về chữ đã bấm được, hoặc None nếu không thấy nút nào.
    """
    deadline = time.time() + timeout / 1000.0
    while time.time() < deadline:
        _dismiss_notice(page, timeout=200)
        for text in texts:
            try:
                el = page.get_by_role(role, name=text, exact=True).first
                if el.count() > 0 and el.is_visible():
                    el.scroll_into_view_if_needed(timeout=1500)
                    el.click()
                    return text
            except Exception:
                continue
        page.wait_for_timeout(250)
    return None


def _fill_by_label(page, label_texts, value, timeout=5000):
    """Điền vào ô nhập nằm gần một nhãn chữ (vd 'Giá từ').

    Thử get_by_label, rồi tìm nhãn và lấy ô input bên trong cùng khối cha.
    """
    if not value:
        return False
    for label in label_texts:
        pat = re.compile(re.escape(label), re.I)
        try:
            field = page.get_by_label(pat).first
            if field.count() > 0:
                field.scroll_into_view_if_needed(timeout=2000)
                field.wait_for(state="visible", timeout=timeout)
                field.fill(value)
                return True
        except Exception:
            pass
        try:
            box = page.get_by_text(pat).first
            box.wait_for(state="visible", timeout=timeout)
            box.scroll_into_view_if_needed(timeout=2000)
            container = box.locator("xpath=ancestor::*[.//input][1]")
            field = container.locator("input").first
            field.scroll_into_view_if_needed(timeout=2000)
            field.wait_for(state="visible", timeout=timeout)
            field.fill(value)
            return True
        except Exception:
            continue
    return False


def step1_select_video(page, job):
    """Bước 1: vào trang tạo, tham gia chiến dịch, gắn file video."""
    if not _create_page_ready(page):
        print("  ... đang vào trang tạo Tripc ...", flush=True)
        page.goto(CREATE_URL, wait_until="domcontentloaded")
        print("  ... đã vào trang tạo.", flush=True)
        page.wait_for_timeout(800)
    _dismiss_notice(page, timeout=1200)

    # Đợi trang tải xong danh sách chiến dịch hoặc hiện ô tải video (tối đa 20s).
    for _ in range(20):
        _dismiss_notice(page, timeout=250)
        if _create_page_ready(page):
            break
        page.wait_for_timeout(500)

    file_inputs = page.locator("input[type=file]")
    if file_inputs.count() == 0:
        clicked = _click_text(page, ["Join this campaign",
                                     "Tham gia chiến dịch này",
                                     "Tham gia chiến dịch"], timeout=5000)
        if clicked:
            print(f"  ... đã bấm '{clicked}'")
            page.wait_for_timeout(800)
        _dismiss_notice(page, timeout=500)

        for _ in range(30):
            if file_inputs.count() > 0:
                break
            page.wait_for_timeout(500)
    if file_inputs.count() == 0:
        raise RuntimeError("Không tìm thấy ô tải video trên trang tạo.")
    file_inputs.first.set_input_files(job["video_path"])
    print(f"  ... đã chọn video {job['video']}")
    page.wait_for_timeout(1200)


def _find_first_visible(page, locators, timeout=15000):
    """Tìm phần tử đầu tiên hiện trên màn hình từ danh sách locator."""
    deadline = time.time() + timeout / 1000.0
    while time.time() < deadline:
        _dismiss_notice(page, timeout=200)
        for loc in locators:
            try:
                el = loc.first
                if el.count() > 0 and el.is_visible():
                    return el
            except Exception:
                continue
        page.wait_for_timeout(250)
    return None


def step2_location(page, job):
    """Bước 2/4 Gắn Vị trí: nhập địa chỉ, chọn kết quả trên cùng."""
    if not job["dia_diem"]:
        raise RuntimeError("Video này chưa có địa điểm — điền tay trong "
                           "giao diện rồi bấm Tiếp tục trước khi đăng.")
    _dismiss_notice(page, timeout=500)
    search_locators = [
        page.get_by_placeholder(ph)
        for ph in ("Tìm kiếm địa điểm", "Search location",
                   "Search for a location", "Search a location",
                   "Search place", "Search address")
    ] + [
        page.locator("input[placeholder*='địa điểm' i], "
                     "input[placeholder*='location' i], "
                     "input[placeholder*='tìm kiếm' i], "
                     "input[placeholder*='search' i]")
    ]
    search = _find_first_visible(page, search_locators, timeout=15000)
    if search is None:
        raise RuntimeError("Không tìm thấy ô tìm kiếm địa điểm ở Bước 2.")
    search.click()
    search.fill(job["dia_diem"])
    page.wait_for_timeout(800)
    # Kết quả hiện dưới ô tìm kiếm — chọn kết quả trên cùng.
    option_locators = [
        page.locator("[role='option']"),
        page.locator("[role='listbox'] >> *"),
        page.locator(".pac-item"),
        page.get_by_text(job["dia_diem"]),
    ]
    picked_el = _find_first_visible(page, option_locators, timeout=4500)
    if picked_el is None:
        # Dự phòng: bấm mũi tên xuống + Enter để chọn kết quả đầu tiên.
        search.press("ArrowDown")
        page.wait_for_timeout(300)
        search.press("Enter")
        print("  ... đã chọn kết quả tìm kiếm đầu tiên (phím mũi tên)")
    else:
        picked_el.click()
        print(f"  ... đã chọn địa điểm: {job['dia_diem']}")
    page.wait_for_timeout(500)
    if not _click_text(page, ["Tiếp tục", "Continue", "Next"]):
        raise RuntimeError("Không tìm thấy nút Tiếp tục ở bước Gắn Vị trí.")


CATEGORY_ALIASES = {
    "Nhà ở": ["Nhà ở", "Housing"],
    "Ăn": ["Ăn", "Ăn uống", "Eat"],
    "Uống": ["Uống", "Đồ uống", "Drink"],
    "Khách sạn": ["Khách sạn", "Hotel"],
    "Co-work": ["Co-work", "Không gian làm việc chung", "Coworking"],
    "Thể dục": ["Thể dục", "Sự thích hợp", "Fitness"],
    "Sự kiện": ["Sự kiện", "Event", "Events"],
    "Di chuyển": ["Di chuyển", "Chuyên chở", "Transport"],
    "Y tế": ["Y tế", "Chăm sóc sức khỏe", "Health"],
    "Mua sắm": ["Mua sắm", "Cửa hàng", "Shopping"],
    "Vui chơi": ["Vui chơi", "Entertainment"],
    "Định cư": ["Định cư", "Relocation"],
    "Dịch vụ nhà": ["Dịch vụ nhà", "Home services"],
    "Khác": ["Khác", "Other"],
}


def _click_category(page, name):
    """Chọn danh mục ở Bước 3, hỗ trợ tên mới/cũ trên giao diện TripC."""
    candidates = list(dict.fromkeys(CATEGORY_ALIASES.get(name, [name]) + [name]))
    for exact in (True, False):
        for cand in candidates:
            try:
                btn = page.get_by_role("button", name=cand, exact=exact).first
                if btn.count() > 0:
                    btn.scroll_into_view_if_needed(timeout=3000)
                    btn.wait_for(state="visible", timeout=3000)
                    btn.click()
                    return cand
            except Exception:
                continue
    return None


def _click_detail_chip(page, detail):
    """Chọn chip loại chi tiết ở Bước 3 (nút hoặc thẻ văn bản)."""
    for loc in (
        page.get_by_role("button", name=detail, exact=True).first,
        page.get_by_role("button", name=detail, exact=False).first,
        page.get_by_text(detail, exact=True).first,
    ):
        try:
            if loc.count() > 0:
                loc.scroll_into_view_if_needed(timeout=2000)
                loc.wait_for(state="visible", timeout=3000)
                loc.click()
                return True
        except Exception:
            continue
    return False


def step3_details(page, job):
    """Bước 3/4 Thêm Chi tiết: mô tả, danh mục, loại chi tiết, giá,
    đường dẫn, giảm giá, hashtag."""
    _dismiss_notice(page, timeout=500)
    caption_locators = [
        page.get_by_placeholder("Điểm nổi bật là gì? (tùy chọn)"),
        page.locator("textarea").first,
    ]
    caption = _find_first_visible(page, caption_locators, timeout=15000)
    if caption is None:
        raise RuntimeError("Không tìm thấy màn hình Thêm Chi tiết (Bước 3).")
    if job["mo_ta"]:
        text = job["mo_ta"][:1000]
        caption.click()
        if len(text) > 1:
            caption.fill(text[:-1])
            caption.press("End")
            caption.type(text[-1])
        else:
            caption.fill(text)
        print("  ... đã điền mô tả ngắn")
    picked_cat = _click_category(page, job["danh_muc"])
    if not picked_cat:
        raise RuntimeError(
            f"Không tìm thấy danh mục '{job['danh_muc']}' — kiểm tra xem "
            "trang TripC có đang để ngôn ngữ Tiếng Việt không."
        )
    print(f"  ... đã chọn danh mục: {picked_cat}")
    page.wait_for_timeout(600)
    for detail in job["loai_chi_tiet"] + job["loai_khac"]:
        if _click_detail_chip(page, detail):
            print(f"  ... đã chọn loại chi tiết: {detail}")
        else:
            print(f"  ... (cảnh báo) không bấm được loại chi tiết: {detail}")
    if job["gia_tu"]:
        filled_price = _fill_by_label(
            page,
            ["Giá từ", "Thuê từ", "Giá thuê từ", "Giá khởi điểm",
             "Mức giá", "Price from", "Starting price", "Rent from"],
            job["gia_tu"],
            timeout=3000,
        )
        if not filled_price:
            for sel in ("input[type='number']",
                        "input[placeholder*='VND' i]",
                        "input[placeholder*='giá' i]",
                        "input[placeholder*='price' i]"):
                try:
                    field = page.locator(sel).first
                    if field.count() > 0:
                        field.scroll_into_view_if_needed(timeout=2000)
                        field.wait_for(state="visible", timeout=2000)
                        field.fill(job["gia_tu"])
                        filled_price = True
                        break
                except Exception:
                    continue
        if filled_price:
            print(f"  ... đã điền giá từ: {job['gia_tu']} VND")
        else:
            print("  ... (cảnh báo) không điền được ô Giá từ")
    if job["duong_dan_dat_cho"]:
        _fill_by_label(page, ["Đường dẫn đặt chỗ / mua",
                              "Đường dẫn đặt chỗ", "Booking link"],
                       job["duong_dan_dat_cho"])
    if job["giam_gia"]:
        try:
            page.get_by_text("Có chương trình giảm giá?").first.click()
            print("  ... đã bật giảm giá")
        except Exception:
            print("  ... (cảnh báo) không bật được giảm giá")
    for tag in job["hashtag"]:
        try:
            box = page.locator("input[placeholder*='hashtag' i], "
                               "input[placeholder*='#' i]").first
            if box.count() == 0 or not box.is_visible():
                add_pat = re.compile(
                    r"(?:\+\s*)?(thêm hashtag|add hashtag|thêm thẻ)", re.I
                )
                clicked_add = False
                for add_loc in (
                    page.get_by_role("button", name=add_pat).first,
                    page.get_by_text(add_pat).first,
                ):
                    try:
                        if add_loc.count() > 0:
                            add_loc.scroll_into_view_if_needed(timeout=2000)
                            add_loc.wait_for(state="visible", timeout=3000)
                            add_loc.click()
                            clicked_add = True
                            page.wait_for_timeout(300)
                            break
                    except Exception:
                        continue
                if not clicked_add:
                    raise RuntimeError("Không thấy nút thêm hashtag")
            box.scroll_into_view_if_needed(timeout=2000)
            box.wait_for(state="visible", timeout=5000)
            box.fill(tag)
            box.press("Enter")
            page.wait_for_timeout(200)
            print(f"  ... đã thêm hashtag: {tag}")
        except Exception:
            print(f"  ... (cảnh báo) không thêm được hashtag: {tag}")
    page.wait_for_timeout(400)
    if not _click_text(page, ["Tiếp tục", "Continue", "Next"]):
        raise RuntimeError("Không tìm thấy nút Tiếp tục ở bước Thêm Chi tiết.")


def step4_post(page, job, dry_run=False):
    """Bước 4/4 Chia Sẻ & Kiếm Tiền: kiểm tra xem trước rồi bấm Đăng."""
    preview = page.get_by_text(job["dia_diem"][:40])
    try:
        preview.first.wait_for(state="visible", timeout=6000)
        print("  ... màn hình xem trước hiện đúng địa điểm")
    except Exception:
        print("  ... (cảnh báo) không thấy tên địa điểm ở màn hình xem trước")
    if dry_run:
        print("  ... DRY RUN: dừng trước nút Đăng, không đăng thật.")
        return False

    post_button = None
    clicked = None
    for name in ("Đăng & Kiếm Tcent", "Post & Earn Tcent"):
        candidate = page.get_by_role("button", name=name, exact=True).first
        try:
            if candidate.count() > 0 and candidate.is_visible():
                post_button = candidate
                clicked = name
                break
        except Exception:
            continue
    if post_button is None:
        raise RuntimeError("Không tìm thấy nút Đăng & Kiếm Tcent.")

    api_success = False
    api_failure = None
    try:
        with page.expect_response(
            lambda response: (
                response.request.method in ("POST", "PUT", "PATCH")
                and "tripc.vn" in (response.url or "")
            ),
            timeout=10000,
        ) as response_info:
            post_button.scroll_into_view_if_needed(timeout=1500)
            post_button.click()
        response = response_info.value
        status = response.status
        print(f"  ... Tripc API response: HTTP {status}")
        if 200 <= status < 400:
            api_success = True
        else:
            api_failure = f"Tripc trả HTTP {status}"
    except Exception as e:
        if "Timeout" not in type(e).__name__ and "timeout" not in str(e).lower():
            api_failure = str(e)
    print(f"  ... đã bấm {clicked}, chờ xác nhận tối đa 10 giây ...")

    deadline = time.time() + 10
    success_patterns = (
        "đăng thành công",
        "đã đăng",
        "bài viết đã",
        "successfully posted",
        "post published",
        "published successfully",
        "đã gửi",
        "đang chờ kiểm duyệt",
        "chờ duyệt",
        "pending review",
        "awaiting review",
    )
    while time.time() < deadline:
        page.wait_for_timeout(500)
        try:
            body = (page.locator("body").inner_text(timeout=1500) or "").lower()
        except Exception:
            body = ""
        if any(pattern in body for pattern in success_patterns):
            print("  ... xác nhận Tripc: bài đăng đã thành công.")
            return True
        if "tripc-select/create" not in (page.url or ""):
            print("  ... xác nhận Tripc: trình duyệt đã rời trang tạo.")
            return True
        try:
            remaining_button = page.get_by_role(
                "button",
                name=re.compile(r"Đăng & Kiếm|Post & Earn", re.I),
            ).first
            if remaining_button.count() == 0 or not remaining_button.is_visible():
                print("  ... xác nhận Tripc: nút Đăng đã biến mất.")
                return True
        except Exception:
            pass
        if api_success:
            print("  ... xác nhận Tripc: API đăng bài trả thành công.")
            return True

    if api_failure:
        raise RuntimeError(api_failure)
    raise RuntimeError(
        "Sau khi bấm Đăng, Tripc không trả xác nhận trong 10 giây "
        "(có thể trang bị treo, popup/validation hoặc mạng chậm).")


# ---------- chạy một video ----------

def upload_one(page, job, dry_run=False):
    """Đăng một video qua đủ 4 bước. Trả về True nếu đăng xong."""
    print(f"Đăng video: {job['video']}")
    print(f"  ... danh mục: {job['danh_muc']} | "
          f"loại: {', '.join(job['loai_chi_tiet'] + job['loai_khac'])} | "
          f"địa điểm: {job['dia_diem']}")
    step1_select_video(page, job)
    step2_location(page, job)
    step3_details(page, job)
    posted = step4_post(page, job, dry_run=dry_run)
    if posted:
        print(f"[OK] Đã đăng xong {job['video']}")
    return posted


# ---------- chạy chính ----------

def login_with_clean_chrome():
    """Mở Chrome thuần (không gắn Playwright/CDP) để đăng nhập Google/Tripc."""
    import subprocess
    exe = find_chrome_exe()
    if not exe:
        raise RuntimeError("Không tìm thấy Google Chrome trên máy.")
    profile = find_chrome_profile()
    print(f"Đang mở Chrome thuần (profile: {profile})...", flush=True)
    print("Hãy đăng nhập Tripc (kể cả bằng Google) trên cửa sổ vừa mở.",
          flush=True)
    print("Đăng nhập xong, ĐÓNG cửa sổ Chrome đó lại rồi chạy tool bình thường.",
          flush=True)
    proc = subprocess.Popen([
        exe,
        f"--user-data-dir={profile}",
        "--no-first-run",
        "--no-default-browser-check",
        "--start-maximized",
        CREATE_URL,
    ])
    proc.wait()
    print("Đã lưu phiên đăng nhập. Giờ bạn có thể chạy: python uploader.py --dry-run")
    return 0


def main(argv):
    if "--login" in argv:
        try:
            return login_with_clean_chrome()
        except RuntimeError as e:
            print(f"[LỖI] {e}")
            return 1

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("[LỖI] Chưa cài Playwright. Chạy lệnh sau rồi chạy lại tool:")
        print("  pip install playwright")
        return 1

    dry_run = "--dry-run" in argv
    one_only = "--one" in argv
    profile_arg = None
    if "--profile" in argv:
        i = argv.index("--profile")
        if i + 1 < len(argv):
            profile_arg = argv[i + 1]
    video_arg = None
    if "--video" in argv:
        i = argv.index("--video")
        if i + 1 < len(argv):
            video_arg = argv[i + 1]

    queue = parse_queue()
    if video_arg:
        queue = [v for v in queue if v == video_arg]
        if not queue:
            print(f"[LỖI] Video {video_arg} không có trong hàng đợi "
                  "(hang-doi-dang.md).")
            return 1
    if not queue:
        print("Hàng đợi đang trống — không có video nào để đăng.")
        return 0
    batch_total = len(queue)
    choices = load_choices()
    if not choices:
        print("[LỖI] Chưa có file lua-chon.json. Mở giao diện "
              "tripc_tool_ui.py, chọn danh mục rồi bấm Tiếp tục trước.")
        return 1
    video_info = parse_video_list()

    jobs = []
    skipped = []
    for name in queue:
        path = os.path.join(MP4_DIR, name)
        if not os.path.isfile(path):
            print(f"[LỖI] Không tìm thấy file video: {path} — bỏ qua.")
            skipped.append((name, "khong_tim_thay_file"))
            continue
        job = merge_job(name, choices, video_info)
        if job is None:
            print(f"[LỖI] Video {name} chưa chọn danh mục trong giao diện "
                  "— bỏ qua.")
            skipped.append((name, "chua_chon_danh_muc"))
            continue
        jobs.append(job)
    if not jobs:
        print("Không có video nào đủ thông tin để đăng.")
        return 1
    if one_only:
        jobs = jobs[:1]
    print(f"Chuẩn bị đăng {len(jobs)} video trong batch {batch_total}"
          + (" (DRY RUN — không đăng thật)" if dry_run else ""))
    if len(skipped):
        print(f"  ... Chờ kiểm tra trước batch: bỏ qua {len(skipped)} video.")
        for name, reason in skipped:
            print(f"  ... Bỏ qua {name}: {reason}")

    failures = 0
    posted_count = 0
    failed_count = 0
    if "--close-chrome" in argv:
        print("  ... (lưu ý) tool dùng profile riêng nên không cần "
              "đóng Chrome cá nhân (--close-chrome).", flush=True)
    with sync_playwright() as playwright:
        try:
            browser, page = open_browser(playwright, profile_arg)
            ensure_logged_in(page)
        except RuntimeError as e:
            print(f"[LỖI] {e}")
            return 1
        try:
            for idx, job in enumerate(jobs):
                try:
                    posted = upload_one(page, job, dry_run=dry_run)
                    if posted:
                        remove_from_queue(job["video"])
                        posted_count += 1
                        failures = 0
                    else:
                        failures = 0  # dry-run không tính là lỗi
                except Exception as e:
                    failed_count += 1
                    failures += 1
                    print(f"[LỖI] {job['video']}: {e}")
                    shot = os.path.join(
                        BASE_DIR, f"loi-{job['video']}.png")
                    try:
                        page.screenshot(path=shot)
                        print(f"  ... đã chụp màn hình lỗi: {shot}")
                    except Exception:
                        pass
                    if failures >= MAX_CONSECUTIVE_FAILURES:
                        print(f"[DỪNG] Lỗi {failures} video liên tiếp, "
                              "dừng lại để kiểm tra.")
                        break
                if idx < len(jobs) - 1:
                    print(f"  ... nghỉ {PAUSE_BETWEEN_VIDEOS}s trước video "
                          "tiếp theo ...")
                    time.sleep(PAUSE_BETWEEN_VIDEOS)
        finally:
            try:
                browser.close()
            except Exception:
                pass
    if dry_run:
        print("Hoàn tất DRY RUN.")
    else:
        print(
            f"Hoàn tất batch {batch_total}: đăng thành công "
            f"{posted_count}; lỗi {failed_count}; bỏ qua trước khi chạy "
            f"{len(skipped)}."
        )
        for name, reason in skipped:
            print(f"  ... Bỏ qua {name}: {reason}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
