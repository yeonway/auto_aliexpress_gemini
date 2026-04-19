# yeonwoo_allinone.py
# - Windows: pywin32 필요(창 배치)
# - Scrape+Gemini: playwright, python-dotenv, google-genai 필요
# - 좌표 캡처(화면): mss, pillow 필요  ->  pip install mss pillow

from __future__ import annotations

import os
import re
import time
import argparse
import subprocess
import ctypes
import ctypes.wintypes
from pathlib import Path
from typing import TYPE_CHECKING, Optional

# =========================
# Windows 전용: 창 배치
# =========================
IS_WINDOWS = (os.name == "nt")
_win32_available = False

if TYPE_CHECKING:
    import win32gui
    import win32con
    import win32process

if IS_WINDOWS:
    try:
        import win32gui  # type: ignore[no-redef]
        import win32con  # type: ignore[no-redef]
        import win32process  # type: ignore[no-redef]
        _win32_available = True
    except Exception:
        pass

# =========================
# Scrape / Gemini
# =========================
from dotenv import load_dotenv
from playwright.sync_api import sync_playwright
from google import genai
from google.genai import types as genai_types

# =========================
# 좌표 캡처 (mss)
# =========================
try:
    import mss
    import mss.tools
    _mss_ok = True
except Exception:
    _mss_ok = False

# =========================
# DPI Aware (Windows)
# =========================
if IS_WINDOWS:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

# =========================
# 경로/프로필 (Windows)
# =========================
CHROME_EXE = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
VSCODE_EXE = r"C:\Users\HOME\AppData\Local\Programs\Microsoft VS Code\Code.exe"
CHROME_PROFILE = "Profile 17"
CHROME_USER_DATA = r"C:\Users\HOME\AppData\Local\Google\Chrome\User Data"

# =========================
# URL (레이아웃용)
# =========================
URL_ALI     = "https://www.aliexpress.com/"
URL_YT      = "https://www.youtube.com/@%EC%9D%B4%EB%A7%A8/posts"
URL_TISTORY = "https://eman.tistory.com/manage/newpost/"

# =========================
# 옵션
# =========================
TIMEOUT_SEC = 25
USE_WORKAREA = False
OVERLAP = 6

# ALI: urls.txt 탭으로 같이 열기
ALI_TABS_FROM_URLS_TXT = True
ALI_TABS_LIMIT = 0  # 0이면 제한 없음

# 창 안정화 재시도
STABILIZE_RETRY = 2          # 속도 위해 3 -> 2 권장
STABILIZE_DELAY = 0.35       # 속도 위해 0.6 -> 0.35 권장

# 레이아웃 완료 후 ALI 최소화 방지 감시
ALI_WATCHDOG_SEC = 12.0      # 속도 위해 20 -> 12 권장(필요하면 다시 늘려)
ALI_WATCHDOG_INTERVAL = 0.25

# =========================
# ALI 캡처 좌표 (대각선 두 점)
# =========================
ALI_CAP_X1, ALI_CAP_Y1 = 830, 700
ALI_CAP_X2, ALI_CAP_Y2 = 30, 240

CAPTURE_DIR = Path("output") / "captures"
CAPTURE_DIR.mkdir(parents=True, exist_ok=True)
CAPTURE_FILENAME = "ali_capture.png"

# =========================
# 출력 폴더
# =========================
OUTPUT_DIR = Path("output")
OUTPUT_DIR.mkdir(exist_ok=True)

# =========================
# 파일명 유틸
# =========================
def safe_filename(name: str, fallback: str) -> str:
    s = re.sub(r'[\\/:*?"<>|]+', "_", (name or "").strip())
    s = re.sub(r"\s+", " ", s).strip()
    s = s[:80].strip("_") or fallback
    return s

# =========================
# 화면/작업영역 (Windows)
# =========================
def get_work_area():
    SPI_GETWORKAREA = 0x0030
    rect = ctypes.wintypes.RECT()
    ctypes.windll.user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(rect), 0)
    return rect.left, rect.top, rect.right, rect.bottom

def get_screen_area():
    sw = ctypes.windll.user32.GetSystemMetrics(0)
    sh = ctypes.windll.user32.GetSystemMetrics(1)
    return 0, 0, sw, sh

# =========================
# 프로세스 exe 경로 얻기 (Chrome/VSCode 구분용)
# =========================
def get_exe_path_from_pid(pid: int) -> str:
    # QueryFullProcessImageNameW 사용
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return ""
    try:
        buf_len = ctypes.wintypes.DWORD(260)
        buf = ctypes.create_unicode_buffer(260)
        if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(buf_len)):
            return buf.value
        return ""
    finally:
        k32.CloseHandle(h)

def is_chrome_window(hwnd: int) -> bool:
    # VSCode도 Electron이라 class가 비슷하게 나올 수 있어, pid->exe로 chrome만 필터
    try:
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        exe = get_exe_path_from_pid(pid).lower()
        return exe.endswith(r"\chrome.exe")
    except Exception:
        return False

# =========================
# 창 열거/선택 유틸
# =========================
def enum_visible_toplevel_windows():
    """제목 없어도 포함. (hwnd, title, class)"""
    out = []
    def cb(hwnd: int, _: object) -> None:
        try:
            if not win32gui.IsWindowVisible(hwnd):
                return
            if win32gui.GetParent(hwnd) != 0:
                return
            title = win32gui.GetWindowText(hwnd) or ""
            cls = win32gui.GetClassName(hwnd) or ""
            out.append((hwnd, title, cls))
        except Exception:
            pass
    win32gui.EnumWindows(cb, None)
    return out

def get_chrome_hwnds() -> list[int]:
    """현재 떠있는 Chrome 창 hwnd 목록(최상위, visible)"""
    hwnds = []
    for hwnd, _title, _cls in enum_visible_toplevel_windows():
        if is_chrome_window(hwnd):
            hwnds.append(hwnd)
    return hwnds

def find_windows_by_keywords(keywords, exclude_hwnds=None):
    exclude_hwnds = exclude_hwnds or set()
    kw = [k.lower() for k in keywords]
    matches: list[tuple[int, str]] = []
    for hwnd, title, _cls in enum_visible_toplevel_windows():
        if hwnd in exclude_hwnds:
            continue
        t = (title or "").lower()
        if any(k in t for k in kw):
            matches.append((hwnd, title))
    return matches

def get_window_border_size(hwnd: int):
    try:
        DWMAPI = ctypes.windll.dwmapi
        rect_shadow = ctypes.wintypes.RECT()
        hr = DWMAPI.DwmGetWindowAttribute(
            hwnd, ctypes.c_int(9), ctypes.byref(rect_shadow), ctypes.sizeof(rect_shadow)
        )
        if hr == 0:
            rect_window = win32gui.GetWindowRect(hwnd)
            bl = rect_shadow.left - rect_window[0]
            bt = rect_shadow.top - rect_window[1]
            br = rect_window[2] - rect_shadow.right
            bb = rect_window[3] - rect_shadow.bottom
            return bl, bt, br, bb
    except Exception:
        pass
    return 7, 0, 7, 7

def move_window(hwnd: int, x: int, y: int, w: int, h: int):
    win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
    time.sleep(0.03)
    bl, bt, br, bb = get_window_border_size(hwnd)
    adj_x = x - bl
    adj_y = y - bt
    adj_w = w + bl + br
    adj_h = h + bt + bb

    SWP_NOACTIVATE   = 0x0010
    SWP_NOZORDER     = 0x0004
    SWP_FRAMECHANGED = 0x0020
    flags = SWP_NOACTIVATE | SWP_NOZORDER | SWP_FRAMECHANGED

    win32gui.SetWindowPos(hwnd, None, adj_x, adj_y, adj_w, adj_h, flags)

def bring_front(hwnd: int):
    try:
        win32gui.SetForegroundWindow(hwnd)
    except Exception:
        pass

def force_restore(hwnd: int | None):
    if hwnd is None:
        return
    try:
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
    except Exception:
        pass

def is_minimized(hwnd: int | None) -> bool:
    if hwnd is None:
        return False
    try:
        return bool(win32gui.IsIconic(hwnd))
    except Exception:
        return False

def stabilize_layout(ali_hwnd, yt_hwnd, ti_hwnd, vscode_hwnd, ALI_RECT, YT_RECT, TI_RECT, VSCODE_RECT):
    for _ in range(STABILIZE_RETRY):
        force_restore(ali_hwnd)
        force_restore(yt_hwnd)
        force_restore(ti_hwnd)
        force_restore(vscode_hwnd)

        if ali_hwnd is not None:
            move_window(ali_hwnd, *ALI_RECT)
        if yt_hwnd is not None:
            move_window(yt_hwnd, *YT_RECT)
        if ti_hwnd is not None:
            move_window(ti_hwnd, *TI_RECT)
        if vscode_hwnd is not None:
            move_window(vscode_hwnd, *VSCODE_RECT)

        time.sleep(STABILIZE_DELAY)

def keep_ali_alive_after_done(ali_hwnd, ALI_RECT, duration_sec=12.0, interval_sec=0.25):
    if ali_hwnd is None:
        return
    end_t = time.time() + duration_sec
    while time.time() < end_t:
        if is_minimized(ali_hwnd):
            force_restore(ali_hwnd)
            move_window(ali_hwnd, *ALI_RECT)
        time.sleep(interval_sec)

def find_existing_vscode():
    matches = find_windows_by_keywords(["visual studio code", "vscode"])
    if matches:
        return matches[0][0]
    return None

# =========================
# Chrome 프로필 검증
# =========================
def validate_chrome_profile():
    profile_path = Path(CHROME_USER_DATA) / CHROME_PROFILE
    if not profile_path.exists():
        print(f"⚠️ Chrome 프로필 폴더가 존재하지 않음: {profile_path}")
        return False
    return True

# =========================
# urls.txt 읽기
# =========================
def read_urls_txt(path="urls.txt"):
    p = Path(path)
    if not p.exists():
        return []
    urls = []
    for line in p.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        urls.append(s)
    return urls

# =========================
# Chrome 실행 + "새 창 hwnd" 즉시 획득 (제목 매칭 제거!)
# =========================
def _chrome_cmd_base(pos=None, size=None):
    cmd = [CHROME_EXE, f'--profile-directory={CHROME_PROFILE}', "--new-window"]
    if size:
        cmd.append(f"--window-size={int(size[0])},{int(size[1])}")
    if pos:
        cmd.append(f"--window-position={int(pos[0])},{int(pos[1])}")
    return cmd

def launch_chrome_and_get_hwnd(url: str, *, pos=None, size=None, timeout=12.0) -> Optional[int]:
    before = set(get_chrome_hwnds())
    cmd = _chrome_cmd_base(pos=pos, size=size) + [url]
    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    start = time.time()
    while time.time() - start < timeout:
        after = set(get_chrome_hwnds())
        new = list(after - before)
        if new:
            # z-order 상 가장 위에 있는 새 hwnd를 선택
            z = [hwnd for hwnd, _, _ in enum_visible_toplevel_windows() if hwnd in new]
            return z[0] if z else new[0]
        time.sleep(0.10)
    return None

def launch_chrome_tabs_and_get_hwnd(urls: list[str], *, pos=None, size=None, timeout=12.0) -> Optional[int]:
    if not urls:
        return None
    before = set(get_chrome_hwnds())
    cmd = _chrome_cmd_base(pos=pos, size=size) + urls
    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    start = time.time()
    while time.time() - start < timeout:
        after = set(get_chrome_hwnds())
        new = list(after - before)
        if new:
            z = [hwnd for hwnd, _, _ in enum_visible_toplevel_windows() if hwnd in new]
            return z[0] if z else new[0]
        time.sleep(0.10)
    return None

def launch_vscode():
    subprocess.Popen([VSCODE_EXE], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

# =========================
# 좌표 캡처: ALI만
# =========================
def capture_by_diag_points(x1: int, y1: int, x2: int, y2: int, out_path: Path) -> bool:
    if not _mss_ok:
        print("⚠️ mss가 설치되어 있지 않습니다.  pip install mss pillow")
        return False

    left = min(x1, x2)
    top = min(y1, y2)
    right = max(x1, x2)
    bottom = max(y1, y2)
    width = max(1, right - left)
    height = max(1, bottom - top)

    monitor = {"left": int(left), "top": int(top), "width": int(width), "height": int(height)}
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with mss.mss() as sct:
        img = sct.grab(monitor)
        mss.tools.to_png(img.rgb, img.size, output=str(out_path))
    return True

# =========================
# 레이아웃 메인 (4분할 1:1:1:1)
# =========================
def arrange_windows(open_ali_tabs: bool = ALI_TABS_FROM_URLS_TXT, do_capture: bool = True):
    if not IS_WINDOWS or not _win32_available:
        print("⚠️ Windows + pywin32 환경에서만 동작합니다.")
        return

    if not os.path.exists(CHROME_EXE):
        raise SystemExit(f"Chrome 경로 오류: {CHROME_EXE}")
    if not os.path.exists(VSCODE_EXE):
        raise SystemExit(f"VS Code 경로 오류: {VSCODE_EXE}")

    validate_chrome_profile()

    if USE_WORKAREA:
        L, T, R, B = get_work_area()
    else:
        L, T, R, B = get_screen_area()

    W = R - L
    H = B - T
    half_w = W // 2
    half_h = H // 2

    # ✅ 1:1:1:1 (2x2)
    ALI_RECT    = (L,                 T,                 half_w + OVERLAP, half_h + OVERLAP)
    VSCODE_RECT = (L,                 T + half_h - OVERLAP, half_w + OVERLAP, H - half_h + OVERLAP)
    YT_RECT     = (L + half_w - OVERLAP, T,                 W - half_w + OVERLAP, half_h + OVERLAP)
    TI_RECT     = (L + half_w - OVERLAP, T + half_h - OVERLAP, W - half_w + OVERLAP, H - half_h + OVERLAP)

    print("=" * 60)
    print(f"  화면: {W}x{H}  (L={L},T={T},R={R},B={B})")
    print("=" * 60)

    # ── ALI 탭 준비 ──
    ali_tabs = []
    if open_ali_tabs:
        ali_tabs = read_urls_txt("urls.txt")
        if ALI_TABS_LIMIT and ALI_TABS_LIMIT > 0:
            ali_tabs = ali_tabs[:ALI_TABS_LIMIT]

    # ── Chrome 창 3개를 "hwnd 확정"으로 빠르게 띄움 ──
    # ALI는 "열 때부터" 절반(사분면)로
    ali_pos = (L, T)
    ali_size = (half_w, half_h)

    if ali_tabs:
        ali_hwnd = launch_chrome_tabs_and_get_hwnd([URL_ALI, *ali_tabs], pos=ali_pos, size=ali_size, timeout=15.0)
    else:
        ali_hwnd = launch_chrome_and_get_hwnd(URL_ALI, pos=ali_pos, size=ali_size, timeout=15.0)

    yt_hwnd = launch_chrome_and_get_hwnd(URL_YT, pos=(L + half_w, T), size=(half_w, half_h), timeout=15.0)
    ti_hwnd = launch_chrome_and_get_hwnd(URL_TISTORY, pos=(L + half_w, T + half_h), size=(half_w, half_h), timeout=15.0)

    # ── VS Code: 열려있으면 재사용, 없으면 실행 ──
    vscode_hwnd = find_existing_vscode()
    if vscode_hwnd is None:
        launch_vscode()
        # VSCode 뜰 때까지 짧게 폴링(고정 sleep 제거)
        start = time.time()
        while time.time() - start < 10.0 and vscode_hwnd is None:
            vscode_hwnd = find_existing_vscode()
            time.sleep(0.10)

    # ── 배치(ALI/YT/TI/VSCode) ──
    if ali_hwnd is None:
        print("⚠️ ALI 창 hwnd 획득 실패")
    if yt_hwnd is None:
        print("⚠️ YT 창 hwnd 획득 실패")
    if ti_hwnd is None:
        print("⚠️ Tistory 창 hwnd 획득 실패")
    if vscode_hwnd is None:
        print("⚠️ VS Code 창 hwnd 획득 실패")

    if ali_hwnd is not None:
        move_window(ali_hwnd, *ALI_RECT)
    if yt_hwnd is not None:
        move_window(yt_hwnd, *YT_RECT)
    if ti_hwnd is not None:
        move_window(ti_hwnd, *TI_RECT)
    if vscode_hwnd is not None:
        move_window(vscode_hwnd, *VSCODE_RECT)

    # 안정화(짧게)
    stabilize_layout(ali_hwnd, yt_hwnd, ti_hwnd, vscode_hwnd, ALI_RECT, YT_RECT, TI_RECT, VSCODE_RECT)

    # VS Code 맨 위
    if vscode_hwnd is not None:
        win32gui.SetWindowPos(
            vscode_hwnd, win32con.HWND_TOP, 0, 0, 0, 0,
            win32con.SWP_NOSIZE | win32con.SWP_NOMOVE | win32con.SWP_NOACTIVATE
        )
        bring_front(vscode_hwnd)

    # ALI 뒤늦은 최소화 방지 감시
    keep_ali_alive_after_done(ali_hwnd, ALI_RECT, duration_sec=ALI_WATCHDOG_SEC, interval_sec=ALI_WATCHDOG_INTERVAL)

    # ✅ ALI 영역만 좌표로 캡처
    if do_capture:
        out_path = CAPTURE_DIR / CAPTURE_FILENAME
        ok = capture_by_diag_points(ALI_CAP_X1, ALI_CAP_Y1, ALI_CAP_X2, ALI_CAP_Y2, out_path)
        if ok:
            print(f"📸 ALI 캡처 저장: {out_path}")

    print("✅ 레이아웃 완료")

# =========================
# Scrape (유지)
# =========================
def scrape(url: str) -> dict:
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        page = b.new_page()
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(2000)
        except Exception as e:
            print(f"⚠️ 페이지 로드 실패 ({url}): {e}")
            b.close()
            return {"url": url, "title": "", "raw_text": ""}

        h1 = page.query_selector("h1")
        title = h1.inner_text() if h1 else ""
        body = page.inner_text("body")
        b.close()
    return {"url": url, "title": title.strip(), "raw_text": body.strip()}

def run_scrape_and_generate(
    urls_path="urls.txt",
    system_path="prompt_system.txt",
    disclaimer_path="disclaimer.txt",
    model_name="models/gemini-2.5-flash",
    temperature=0.2,
):
    load_dotenv()
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise SystemExit("GEMINI_API_KEY가 .env 또는 환경변수에 없습니다.")

    system = Path(system_path).read_text(encoding="utf-8")
    disclaimer = Path(disclaimer_path).read_text(encoding="utf-8")

    urls = [
        u.strip()
        for u in Path(urls_path).read_text(encoding="utf-8").splitlines()
        if u.strip() and not u.strip().startswith("#")
    ]
    if not urls:
        print("⚠️ urls.txt에 처리할 URL이 없습니다.")
        return

    client = genai.Client(api_key=api_key)

    for i, url in enumerate(urls, 1):
        print(f"\n[{i}/{len(urls)}] 스크랩: {url}")
        data = scrape(url)
        if not data["raw_text"]:
            print(f"⚠️ 텍스트가 없으므로 건너뜁니다: {url}")
            continue

        prompt = (
            f"[상품 링크]\n{data['url']}\n\n"
            f"[상품 제목]\n{data['title']}\n\n"
            f"[원문 텍스트]\n{data['raw_text']}\n\n"
            f"[disclaimer]\n{disclaimer}\n"
        )

        res = client.models.generate_content(
            model=model_name,
            contents=prompt,
            config=genai_types.GenerateContentConfig(
                system_instruction=system,
                temperature=float(temperature),
            ),
        )

        fname = safe_filename(data["title"], f"product_{i:03d}")
        out_path = OUTPUT_DIR / f"{fname}.txt"
        out_path.write_text(res.text or "", encoding="utf-8")
        print(f"✅ 저장: {out_path}")

# =========================
# CLI
# =========================
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--layout", action="store_true", help="창 배치 실행 (Windows)")
    ap.add_argument("--scrape", action="store_true", help="urls.txt 스크랩 + Gemini 생성 실행")
    ap.add_argument("--model", default="models/gemini-2.5-flash")
    ap.add_argument("--temp", default=0.2, type=float)

    ap.add_argument("--ali-tabs", action="store_true", help="layout 실행 시 urls.txt를 알리 탭으로 오픈")
    ap.add_argument("--no-ali-tabs", action="store_true", help="layout 실행 시 알리 탭 오픈 비활성화")

    ap.add_argument("--capture", action="store_true", help="레이아웃 완료 후 ALI 좌표 캡처 저장(기본 켜짐)")
    ap.add_argument("--no-capture", action="store_true", help="캡처 비활성화")

    args = ap.parse_args()

    do_layout = args.layout or (not args.layout and not args.scrape)
    do_scrape = args.scrape or (not args.layout and not args.scrape)

    if args.ali_tabs:
        open_ali_tabs = True
    elif args.no_ali_tabs:
        open_ali_tabs = False
    else:
        open_ali_tabs = ALI_TABS_FROM_URLS_TXT

    if args.no_capture:
        do_capture = False
    elif args.capture:
        do_capture = True
    else:
        do_capture = True  # 기본: 캡처 켜짐

    if do_layout:
        arrange_windows(open_ali_tabs=open_ali_tabs, do_capture=do_capture)

    if do_scrape:
        run_scrape_and_generate(model_name=args.model, temperature=args.temp)

    print("\n🎉 전체 완료")

if __name__ == "__main__":
    main()
