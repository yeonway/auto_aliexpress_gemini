# pip install pywin32
import os
import time
import subprocess
import ctypes
import ctypes.wintypes

import win32gui
import win32con

# =========================
# DPI Aware
# =========================
try:
    ctypes.windll.user32.SetProcessDPIAware()
except Exception:
    pass

# =========================
# 경로/프로필
# =========================
CHROME_EXE = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
VSCODE_EXE = r"C:\Users\HOME\AppData\Local\Programs\Microsoft VS Code\Code.exe"
CHROME_PROFILE = "Profile 17"

# =========================
# URL
# =========================
URL_ALI     = "https://www.aliexpress.com/"
URL_GPT     = "https://chatgpt.com/g/g-p-68c168ff7df481918fee20e2965788aa-yeon-woo/project"
URL_YT      = "https://www.youtube.com/@%EC%9D%B4%EB%A7%A8/posts"
URL_TISTORY = "https://eman.tistory.com/manage/newpost/"

# =========================
# 옵션
# =========================
TIMEOUT_SEC = 25

# True면 작업표시줄 제외한 영역 기준 / False면 2560x1440 전체 기준
USE_WORKAREA = False

# 왼쪽/오른쪽 경계에서 창들이 겹치는 양 (px)
# 그림자/테두리 틈을 가리기 위함. 너무 크면 위치 이상해질 수 있음
OVERLAP = 6

# =========================
# 화면/작업영역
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
# 창 유틸
# =========================
def enum_windows():
    """z-order 상단부터 EnumWindows가 주는 순서로 (hwnd, title)"""
    out = []
    def cb(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd):
            return
        if win32gui.GetParent(hwnd) != 0:
            return
        title = win32gui.GetWindowText(hwnd) or ""
        if title.strip():
            out.append((hwnd, title))
    win32gui.EnumWindows(cb, None)
    return out

def get_window_border_size(hwnd):
    """창의 외부 테두리(border+shadow) 크기를 조회한다.
    Windows 10/11의 그림자 포함 프레임을 반환한다."""
    # DWM 그림자 영역 조회
    try:
        DWMAPI = ctypes.windll.dwmapi
        rect_shadow = ctypes.wintypes.RECT()
        # DWMAPI.DwmGetWindowAttribute 의 DWMWA_EXTENDED_FRAME_BOUNDS = 9
        hr = DWMAPI.DwmGetWindowAttribute(
            hwnd,
            ctypes.c_int(9),          # DWMWA_EXTENDED_FRAME_BOUNDS
            ctypes.byref(rect_shadow),
            ctypes.sizeof(rect_shadow)
        )
        if hr == 0:
            # 실제 창 좌표(프레임 포함)를 조회
            rect_window = win32gui.GetWindowRect(hwnd)
            # border = 실제프레임 - DWM확장프레임 차이
            border_left   = rect_shadow.left   - rect_window[0]
            border_top    = rect_shadow.top    - rect_window[1]
            border_right  = rect_window[2]     - rect_shadow.right
            border_bottom = rect_window[3]     - rect_shadow.bottom
            return border_left, border_top, border_right, border_bottom
    except Exception:
        pass
    # fallback: 일반적인 Windows 10/11 그림자 크기
    return 7, 0, 7, 7

def move_window(hwnd, x, y, w, h):
    """그림자/테두리 보상을 적용하여 창을 정확한 위치·크기로 배치한다."""
    win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)

    bl, bt, br, bb = get_window_border_size(hwnd)

    # 원하는 영역을 덮으려면 테두리만큼 밖으로 확장해야 함
    adj_x = x - bl
    adj_y = y - bt
    adj_w = w + bl + br
    adj_h = h + bt + bb

    # SWP_NOACTIVATE | SWP_NOZORDER | SWP_FRAMECHANGED
    SWP_NOACTIVATE  = 0x0010
    SWP_NOZORDER    = 0x0004
    SWP_FRAMECHANGED = 0x0020
    flags = SWP_NOACTIVATE | SWP_NOZORDER | SWP_FRAMECHANGED

    win32gui.SetWindowPos(hwnd, None, adj_x, adj_y, adj_w, adj_h, flags)

def bring_front(hwnd):
    try:
        win32gui.SetForegroundWindow(hwnd)
    except Exception:
        pass

def find_windows_by_keywords(keywords, exclude_hwnds=None):
    """키워드가 하나라도 포함된 창들을 z-order 순서대로 반환"""
    exclude_hwnds = exclude_hwnds or set()
    kw = [k.lower() for k in keywords]
    matches = []
    for hwnd, title in enum_windows():
        if hwnd in exclude_hwnds:
            continue
        t = title.lower()
        if any(k in t for k in kw):
            matches.append((hwnd, title))
    return matches

def wait_and_pick(keywords, used_hwnds, timeout=TIMEOUT_SEC):
    """keywords에 매칭되는 창 중 '아직 안쓴 창'을 하나 고른다."""
    start = time.time()
    while time.time() - start < timeout:
        matches = find_windows_by_keywords(keywords, used_hwnds)
        if matches:
            hwnd, title = matches[0]  # z-order 상 가장 위
            used_hwnds.add(hwnd)
            return hwnd
        time.sleep(0.25)
    raise RuntimeError(f"창 못 찾음: {keywords}")

# =========================
# 실행
# =========================
def launch_chrome(url):
    subprocess.Popen(
        [CHROME_EXE, f'--profile-directory={CHROME_PROFILE}', "--new-window", url],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )

def launch_vscode():
    subprocess.Popen([VSCODE_EXE], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

# =========================
# 메인
# =========================
def main():
    if not os.path.exists(CHROME_EXE):
        raise SystemExit(f"Chrome 경로 오류: {CHROME_EXE}")
    if not os.path.exists(VSCODE_EXE):
        raise SystemExit(f"VS Code 경로 오류: {VSCODE_EXE}")

    # ─── 영역 기본값 ───
    if USE_WORKAREA:
        L, T, R, B = get_work_area()
    else:
        L, T, R, B = get_screen_area()

    W = R - L   # 전체 가로 (예: 2560)
    H = B - T   # 전체 세로 (예: 1440)

    # ─── 기본 분할 크기 ───
    left_w      = W // 2                # 왼쪽 절반 너비  (1280)
    right_w     = W - left_w            # 오른쪽 절반 너비 (1280)
    half_h      = H // 2                # 위절반 높이      (720)
    bottom_h    = H - half_h            # 아래절반 높이    (720)
    right_half_w = right_w // 2         # 오른쪽을 다시 반으로 (640)

    # ─────────────────────────────────────────────
    # 레이아웃 (모두 x, y, width, height)
    #
    # ┌─────────────────┬─────────────────┐
    # │  ALI (배경)      │  GPT            │  ← 위절반
    # │  왼쪽 전체       ├────────┬────────┤
    # │                 │  YT    │  TI    │  ← 아래절반
    # │  ┌────────────┐ │        │        │
    # │  │  VS Code   │ │        │        │  ← 왼쪽 아래에 오버레이
    # │  └────────────┘ │        │        │
    # └─────────────────┴────────┴────────┘
    # ─────────────────────────────────────────────

    # 알리: 왼쪽 절반 전체 (배경 역할)
    #   x=L,  y=T,  w=left_w + OVERLAP (오른쪽 경계 약간 확장), h=H
    ALI_RECT = (
        L,
        T,
        left_w + OVERLAP,
        H
    )

    # VS Code: 왼쪽 아래절반 (알리 위에 오버레이)
    #   x=L,  y=T+half_h,  w=left_w + OVERLAP, h=bottom_h
    VSCODE_RECT = (
        L,
        T + half_h,
        left_w + OVERLAP,
        bottom_h
    )

    # GPT: 오른쪽 위절반
    #   x = left_w - OVERLAP (왼쪽 경계와 겹침),  y = T
    #   w = right_w + OVERLAP (왼쪽으로 약간 확장), h = half_h
    GPT_RECT = (
        L + left_w - OVERLAP,
        T,
        right_w + OVERLAP,
        half_h
    )

    # 유튜브: 오른쪽 아래 왼편
    #   x = left_w - OVERLAP,  y = T + half_h
    #   w = right_half_w + OVERLAP, h = bottom_h
    YT_RECT = (
        L + left_w - OVERLAP,
        T + half_h,
        right_half_w + OVERLAP,
        bottom_h
    )

    # 티스토리: 오른쪽 아래 오른편
    #   x = left_w + right_half_w - OVERLAP (유튜브와 약간 겹침)
    #   y = T + half_h
    #   w = right_w - right_half_w + OVERLAP, h = bottom_h
    TI_RECT = (
        L + left_w + right_half_w - OVERLAP,
        T + half_h,
        right_w - right_half_w + OVERLAP,
        bottom_h
    )

    # ─── 디버그: 각 창의 정확한 좌표/크기 출력 ───
    print("=" * 60)
    print(f"  화면 영역: ({L}, {T}) ~ ({R}, {B})  →  {W}x{H}")
    print("=" * 60)
    print(f"  ALI     : x={ALI_RECT[0]:>5}, y={ALI_RECT[1]:>5}, w={ALI_RECT[2]:>5}, h={ALI_RECT[3]:>5}")
    print(f"  VSCODE  : x={VSCODE_RECT[0]:>5}, y={VSCODE_RECT[1]:>5}, w={VSCODE_RECT[2]:>5}, h={VSCODE_RECT[3]:>5}")
    print(f"  GPT     : x={GPT_RECT[0]:>5}, y={GPT_RECT[1]:>5}, w={GPT_RECT[2]:>5}, h={GPT_RECT[3]:>5}")
    print(f"  YT      : x={YT_RECT[0]:>5}, y={YT_RECT[1]:>5}, w={YT_RECT[2]:>5}, h={YT_RECT[3]:>5}")
    print(f"  TISTORY : x={TI_RECT[0]:>5}, y={TI_RECT[1]:>5}, w={TI_RECT[2]:>5}, h={TI_RECT[3]:>5}")
    print("=" * 60)

    # ─── 창 실행 ───
    launch_chrome(URL_ALI)
    launch_chrome(URL_GPT)
    launch_chrome(URL_YT)
    launch_chrome(URL_TISTORY)
    launch_vscode()

    time.sleep(6)

    # ─── 창 매칭 (중복 없이) ───
    used = set()

    ali_hwnd    = wait_and_pick(["aliexpress"],                          used)
    gpt_hwnd    = wait_and_pick(["chatgpt", "openai"],                   used)
    yt_hwnd     = wait_and_pick(["youtube studio"],                      used)
    ti_hwnd     = wait_and_pick(["tistory", "eman.tistory.com", "티스토리"], used)
    vscode_hwnd = wait_and_pick(["visual studio code", "vscode"],        used)

    # ─── 창 배치 ───
    print("\n  [border 보상 로그]")
    for name, hwnd, rect in [
        ("ALI",     ali_hwnd,    ALI_RECT),
        ("VSCODE",  vscode_hwnd, VSCODE_RECT),
        ("GPT",     gpt_hwnd,    GPT_RECT),
        ("YT",      yt_hwnd,     YT_RECT),
        ("TISTORY", ti_hwnd,     TI_RECT),
    ]:
        bl, bt, br, bb = get_window_border_size(hwnd)
        print(f"  {name:>8}: border L={bl} T={bt} R={br} B={bb}")
        move_window(hwnd, *rect)

    # ─── z-order 정리 ───
    # ALI는 왼쪽 배경 → 항상 제일 뒤
    # VS Code는 ALI 위에 항상 덮어야 함 → ALI 바로 앞으로
    # 나머지(GPT/YT/TI)는 오른쪽이므로 순서 무관
    # 최종 포커스는 VS Code로 잡음 (왼쪽에서 바로 코딩 가능)
    win32gui.SetWindowPos(ali_hwnd,    win32con.HWND_BOTTOM, 0, 0, 0, 0, win32con.SWP_NOSIZE | win32con.SWP_NOMOVE | win32con.SWP_NOACTIVATE)
    win32gui.SetWindowPos(vscode_hwnd, win32con.HWND_TOP,    0, 0, 0, 0, win32con.SWP_NOSIZE | win32con.SWP_NOMOVE | win32con.SWP_NOACTIVATE)
    bring_front(vscode_hwnd)

    print("✅ 완료")

if __name__ == "__main__":
    main()