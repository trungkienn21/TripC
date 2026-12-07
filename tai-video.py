#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Module tải video TikTok về thư mục MP4 cho tool auto-upload Tripc.

Đọc danh sách <link TikTok> | <Tên quán> từ links.txt, tải video không logo
(định dạng .mp4) bằng yt-dlp về thư mục MP4/ với tên file là <Tên quán>.mp4
để gemini.py và uploader.py dùng tiếp.

Cài đặt:
  pip install yt-dlp

Chạy:
  python tai-video.py                 # tải toàn bộ links.txt
  python tai-video.py --dry-run       # xem trước, không tải thật
  python tai-video.py --one "Phở 126" # chỉ tải 1 quán theo tên
  python tai-video.py --file ds.txt   # dùng file link khác
  python tai-video.py --dir K:\\TripC # chỉ định thư mục gốc khác
"""

import argparse
from datetime import datetime
import glob
import os
import re
import sys
import time

DEFAULT_ROOT = r"K:\TripC"
PAUSE_BETWEEN_DOWNLOADS = 2.5  # giây nghỉ giữa các lần tải (2-3s)
MAX_CONSECUTIVE_ERRORS = 3

INVALID_WIN_CHARS_RE = re.compile(r'[\\/:*?"<>|]')
RESERVED_WIN_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}

SAMPLE_LINKS_CONTENT = (
    "# Hướng dẫn: mỗi dòng 1 video theo định dạng: <link TikTok> | <Tên quán> (lưu UTF-8)\n"
    "https://www.tiktok.com/@pho.126.dalat/video/7673783279438269717 | Phở 126\n"
)


# ---------- đường dẫn & cấu hình ----------

def resolve_root_dir(dir_arg=None):
    """Xác định thư mục gốc (ưu tiên --dir, TRIPC_DIR, cạnh script, K:\\TripC)."""
    if dir_arg:
        return os.path.abspath(dir_arg)
    if os.environ.get("TRIPC_DIR"):
        return os.path.abspath(os.environ["TRIPC_DIR"])
    script_dir = os.path.dirname(os.path.abspath(__file__))
    if os.path.isdir(script_dir):
        return script_dir
    return DEFAULT_ROOT


def resolve_links_path(root_dir, file_arg=None):
    """Xác định đường dẫn file chứa danh sách link."""
    if not file_arg:
        return os.path.join(root_dir, "links.txt")
    if os.path.isabs(file_arg):
        return file_arg
    if os.path.exists(file_arg):
        return os.path.abspath(file_arg)
    return os.path.join(root_dir, file_arg)


def ensure_yt_dlp():
    """Kiểm tra yt-dlp đã cài chưa; chưa thì hướng dẫn cài và trả về None."""
    try:
        import yt_dlp
        return yt_dlp
    except ImportError:
        print("[LỖI] Chưa cài yt-dlp. Chạy lệnh sau rồi thử lại:")
        print("  pip install yt-dlp")
        return None


def create_sample_links_file(links_path):
    """Tạo file links.txt mẫu khi chưa tồn tại."""
    parent = os.path.dirname(os.path.abspath(links_path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(links_path, "w", encoding="utf-8") as f:
        f.write(SAMPLE_LINKS_CONTENT)


# ---------- xử lý tên file & đọc/ghi file ----------

def sanitize_filename(name):
    """Làm sạch tên quán thành tên file hợp lệ trên Windows (giữ nguyên dấu)."""
    cleaned = INVALID_WIN_CHARS_RE.sub("-", (name or "").strip())
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    if not cleaned or cleaned.upper() in RESERVED_WIN_NAMES:
        return ""
    return cleaned


def read_links_file(links_path):
    """Đọc links.txt (utf-8-sig), trả về list dict cho từng dòng gốc.

    Mỗi phần tử gồm:
      - raw: dòng gốc (không kèm \\n)
      - kind: 'blank' | 'comment' | 'invalid' | 'entry'
      - link: URL (khi kind == 'entry')
      - name: tên quán (khi kind == 'entry')
      - reason: lý do lỗi (khi kind == 'invalid')
    """
    rows = []
    with open(links_path, "r", encoding="utf-8-sig") as f:
        for raw_line in f:
            raw = raw_line.rstrip("\r\n")
            stripped = raw.strip()
            if not stripped:
                rows.append({"raw": raw, "kind": "blank"})
                continue
            if stripped.startswith("#"):
                rows.append({"raw": raw, "kind": "comment"})
                continue
            if "|" not in raw:
                rows.append({
                    "raw": raw,
                    "kind": "invalid",
                    "reason": "thiếu dấu phân cách '|'",
                })
                continue
            left, right = raw.split("|", 1)
            link = left.strip()
            name = right.strip()
            if not link or not name:
                rows.append({
                    "raw": raw,
                    "kind": "invalid",
                    "reason": "link hoặc tên quán bị trống",
                })
                continue
            rows.append({
                "raw": raw,
                "kind": "entry",
                "link": link,
                "name": name,
            })
    return rows


def write_lines_atomic(path, raw_lines):
    """Ghi lại file bằng file tạm + os.replace (ghi nguyên tử)."""
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp_path = f"{path}.tmp.{os.getpid()}"
    content = "\n".join(raw_lines) + ("\n" if raw_lines else "")
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, path)
    except Exception:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
        raise


def append_log(log_path, line):
    """Ghi thêm 1 dòng log UTF-8."""
    parent = os.path.dirname(os.path.abspath(log_path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(line.rstrip("\r\n") + "\n")


def record_done(done_path, link, name, note="", duration_s=None, size_mb=None):
    """Ghi vào links-da-tai.txt theo định dạng chuẩn."""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    parts = [link, name, now]
    if duration_s is not None and size_mb is not None:
        parts.append(f"{duration_s:.1f}s | {size_mb:.2f} MB")
    elif size_mb is not None:
        parts.append(f"{size_mb:.2f} MB")
    if note:
        parts.append(note)
    append_log(done_path, " | ".join(parts))


def record_error(err_log_path, link, name, message):
    """Ghi chi tiết lỗi vào loi-tai-video.log."""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    append_log(err_log_path, f"[{now}] {name} | {link} | {message}")


# ---------- tải video bằng yt-dlp ----------

def _cleanup_temp_files(mp4_dir, video_id=None, extra_paths=()):
    """Xóa file tạm / .part còn sót sau khi tải hoặc đổi tên lỗi."""
    candidates = list(extra_paths)
    if video_id:
        candidates.extend(glob.glob(os.path.join(mp4_dir, f"{video_id}.*")))
    candidates.extend(glob.glob(os.path.join(mp4_dir, "*.part")))
    candidates.extend(glob.glob(os.path.join(mp4_dir, "*.ytdl")))
    for path in set(candidates):
        if path and os.path.isfile(path):
            try:
                os.remove(path)
            except OSError:
                pass


def _is_tiktok_extractor_error(msg):
    """Kiểm tra lỗi có thể do yt-dlp cũ / TikTok đổi cấu trúc hay không."""
    low = (msg or "").lower()
    keywords = (
        "unsupported url",
        "unable to extract",
        "extractor",
        "no video formats",
        "webpage",
        "signature",
    )
    return any(k in low for k in keywords)


class _SilentLogger:
    def debug(self, msg):
        pass

    def warning(self, msg):
        pass

    def error(self, msg):
        pass


def download_one_video(yt_dlp, link, shop_name, mp4_dir):
    """Tải 1 video về mp4_dir bằng tên tạm %(id)s.%(ext)s rồi đổi tên.

    Trả về dict {'dest_path', 'duration', 'size_mb'} hoặc ném RuntimeError.
    """
    safe_name = sanitize_filename(shop_name)
    if not safe_name:
        raise RuntimeError(f"Tên quán '{shop_name}' không hợp lệ sau khi làm sạch.")

    dest_path = os.path.join(mp4_dir, f"{safe_name}.mp4")
    ydl_opts = {
        "outtmpl": os.path.join(mp4_dir, "%(id)s.%(ext)s"),
        "format": "b[ext=mp4]/bv*[ext=mp4]+ba[ext=m4a]/b",
        "merge_output_format": "mp4",
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "logger": _SilentLogger(),
        "retries": 2,
        "socket_timeout": 30,
    }

    video_id = None
    temp_file = None
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(link, download=True)
            if not info:
                raise RuntimeError("yt-dlp không lấy được thông tin video.")
            if "entries" in info and info["entries"]:
                info = next((e for e in info["entries"] if e), None)
                if not info:
                    raise RuntimeError("Không tìm thấy video trong kết quả.")
            video_id = info.get("id")
            duration = info.get("duration")

            prepared = ydl.prepare_filename(info)
            base, _ = os.path.splitext(prepared)
            for candidate in (f"{base}.mp4", prepared):
                if candidate and os.path.isfile(candidate):
                    temp_file = candidate
                    break
            if not temp_file and video_id:
                matches = [
                    p for p in glob.glob(os.path.join(mp4_dir, f"{video_id}.*"))
                    if not p.endswith((".part", ".ytdl"))
                ]
                if matches:
                    temp_file = matches[0]
            if not temp_file or not os.path.isfile(temp_file):
                raise RuntimeError("Không tìm thấy file video sau khi yt-dlp tải xong.")
    except Exception as e:
        _cleanup_temp_files(mp4_dir, video_id=video_id, extra_paths=(temp_file,))
        raise RuntimeError(str(e).strip() or repr(e))

    try:
        os.replace(temp_file, dest_path)
    except Exception as e:
        _cleanup_temp_files(mp4_dir, video_id=video_id, extra_paths=(temp_file,))
        raise RuntimeError(f"Không đổi tên được thành '{safe_name}.mp4': {e}")

    size_mb = os.path.getsize(dest_path) / (1024 * 1024)
    return {
        "dest_path": dest_path,
        "duration": float(duration) if duration is not None else None,
        "size_mb": size_mb,
    }


# ---------- điều phối chính ----------

def parse_args(argv):
    parser = argparse.ArgumentParser(
        description="Tải video TikTok theo danh sách link và đổi tên thành tên quán."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Chỉ liệt kê sẽ xử lí những dòng nào, không tải thật.",
    )
    parser.add_argument(
        "--one",
        metavar="TEN_QUAN",
        help="Chỉ tải dòng đầu tiên khớp chính xác tên quán (không phân biệt hoa/thường).",
    )
    parser.add_argument(
        "--file",
        metavar="DUONG_DAN",
        help="Dùng file link khác thay cho links.txt mặc định.",
    )
    parser.add_argument(
        "--dir",
        metavar="THU_MUC",
        help="Thư mục gốc dự án (mặc định: thư mục chứa script / K:\\TripC).",
    )
    return parser.parse_args(argv)


def _save_remaining_rows(links_path, rows, removed_indices):
    remaining = [
        row["raw"] for idx, row in enumerate(rows)
        if idx not in removed_indices
    ]
    write_lines_atomic(links_path, remaining)


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    args = parse_args(argv)

    yt_dlp = ensure_yt_dlp()
    if yt_dlp is None:
        return 1

    root_dir = resolve_root_dir(args.dir)
    mp4_dir = os.path.join(root_dir, "MP4")
    os.makedirs(mp4_dir, exist_ok=True)

    links_path = resolve_links_path(root_dir, args.file)
    done_path = os.path.join(root_dir, "links-da-tai.txt")
    err_log_path = os.path.join(root_dir, "loi-tai-video.log")

    if not os.path.exists(links_path):
        create_sample_links_file(links_path)
        print(f"Chưa thấy file link tại: {links_path}")
        print("Đã tạo sẵn file mẫu. Hãy điền danh sách '<link TikTok> | <Tên quán>' "
              "vào file rồi chạy lại.")
        return 0

    rows = read_links_file(links_path)
    for idx, row in enumerate(rows, 1):
        if row["kind"] == "invalid":
            print(f"[LỖI ĐỊNH DẠNG] Dòng {idx} ({row['reason']}): {row['raw']}")

    entry_indices = [i for i, r in enumerate(rows) if r["kind"] == "entry"]
    if not entry_indices:
        print("Không có dòng link hợp lệ nào để xử lí.")
        return 0

    # Lọc --one hoặc xác định link trùng nhau
    target_indices = []
    duplicate_indices = []
    if args.one:
        wanted = args.one.strip().casefold()
        for i in entry_indices:
            if rows[i]["name"].strip().casefold() == wanted:
                target_indices.append(i)
                break
        if not target_indices:
            print(f"Không tìm thấy quán '{args.one}' trong {os.path.basename(links_path)}.")
            return 1
    else:
        seen_links = set()
        for i in entry_indices:
            link_key = rows[i]["link"].strip()
            if link_key in seen_links:
                duplicate_indices.append(i)
            else:
                seen_links.add(link_key)
                target_indices.append(i)

    stats = {
        "downloaded": 0,
        "already": 0,
        "photo": 0,
        "duplicate": 0,
        "error": 0,
    }
    error_names = []
    removed_indices = set()

    # Xử lí link trùng trước
    for i in duplicate_indices:
        row = rows[i]
        stats["duplicate"] += 1
        if args.dry_run:
            print(f"  [DRY RUN] Trùng link, sẽ bỏ qua & xóa khỏi file: {row['name']}")
        else:
            record_done(done_path, row["link"], row["name"], note="trùng link")
            removed_indices.add(i)
            _save_remaining_rows(links_path, rows, removed_indices)

    total = len(target_indices)
    consecutive_errors = 0
    did_download_attempt = False

    for pos, idx in enumerate(target_indices, 1):
        row = rows[idx]
        link = row["link"]
        name = row["name"]
        safe_name = sanitize_filename(name)
        dest_path = os.path.join(mp4_dir, f"{safe_name}.mp4") if safe_name else ""

        if "/photo/" in link.lower():
            stats["photo"] += 1
            if args.dry_run:
                print(f"  [DRY RUN] {pos}/{total}: {name} -> BÀI ẢNH (bỏ qua)")
            else:
                print(f"Bỏ qua {pos}/{total}: {name} ... bài ảnh (không phải video).")
                record_done(done_path, link, name, note="bài ảnh, không tải được video")
                removed_indices.add(idx)
                _save_remaining_rows(links_path, rows, removed_indices)
            consecutive_errors = 0
            continue

        if safe_name and os.path.isfile(dest_path):
            stats["already"] += 1
            if args.dry_run:
                print(f"  [DRY RUN] {pos}/{total}: {name} -> ĐÃ CÓ SẴN ({safe_name}.mp4)")
            else:
                print(f"Bỏ qua {pos}/{total}: {name} ... đã có sẵn.")
                record_done(done_path, link, name, note="đã có sẵn")
                removed_indices.add(idx)
                _save_remaining_rows(links_path, rows, removed_indices)
            consecutive_errors = 0
            continue

        if args.dry_run:
            out_label = f"{safe_name}.mp4" if safe_name else "(tên không hợp lệ)"
            print(f"  [DRY RUN] {pos}/{total}: Sẽ tải '{name}' -> MP4\\{out_label}")
            continue

        if did_download_attempt:
            time.sleep(PAUSE_BETWEEN_DOWNLOADS)
        did_download_attempt = True

        print(f"Đang tải {pos}/{total}: {name} ... ", end="", flush=True)
        try:
            res = download_one_video(yt_dlp, link, name, mp4_dir)
            dur = res["duration"]
            dur_str = f"{dur:.1f}s" if dur is not None else "?s"
            print(f"Xong ({dur_str}, {res['size_mb']:.2f} MB).")
            record_done(
                done_path,
                link,
                name,
                duration_s=dur,
                size_mb=res["size_mb"],
            )
            removed_indices.add(idx)
            _save_remaining_rows(links_path, rows, removed_indices)
            stats["downloaded"] += 1
            consecutive_errors = 0
        except Exception as e:
            err_msg = str(e)
            print(f"Lỗi ({err_msg[:120]}).")
            record_error(err_log_path, link, name, err_msg)
            stats["error"] += 1
            error_names.append(name)
            consecutive_errors += 1
            if _is_tiktok_extractor_error(err_msg):
                print("  ... gợi ý: TikTok có thể đã thay đổi, thử chạy "
                      "'pip install -U yt-dlp' rồi thử lại.")
            if consecutive_errors >= MAX_CONSECUTIVE_ERRORS:
                print(f"[DỪNG] Lỗi {consecutive_errors} video liên tiếp, "
                      "dừng lại để kiểm tra mạng hoặc link.")
                break

    if args.dry_run:
        print(
            f"Tổng kết (DRY RUN): sẽ tải {total - stats['already'] - stats['photo']}, "
            f"đã có sẵn {stats['already']}, bài ảnh {stats['photo']}, "
            f"trùng link {stats['duplicate']}."
        )
    else:
        err_detail = f" ({', '.join(error_names)})" if error_names else ""
        print(
            f"Tổng kết: tải được {stats['downloaded']} video, "
            f"đã có sẵn {stats['already']}, bài ảnh {stats['photo']}, "
            f"trùng link {stats['duplicate']}, lỗi {stats['error']}{err_detail}."
        )
    return 1 if stats["error"] and stats["downloaded"] == 0 else 0


if __name__ == "__main__":
    sys.exit(main())
