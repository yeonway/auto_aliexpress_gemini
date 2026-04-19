import json
import time
import threading
import subprocess
import ctypes
import ctypes.wintypes
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

import pyautogui
import pyperclip

# 캡처
try:
    import mss
    import mss.tools
    MSS_OK = True
except Exception:
    MSS_OK = False

# Windows 창 배치
try:
    import win32gui
    import win32con
    import win32process
    WIN32_OK = True
except Exception:
    WIN32_OK = False

# -------------------------
# 안전장치
# -------------------------
pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.03

try:
    ctypes.windll.user32.SetProcessDPIAware()
except Exception:
    pass

DEFAULT_COORDS_PATH = Path("coords.json")

# -------------------------
# 경로 / URL
# -------------------------
CHROME_EXE    = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
CHROME_PROFILE = "Profile 17"
VSCODE_EXE   = r"C:\Users\HOME\AppData\Local\Programs\Microsoft VS Code\Code.exe"

URL_ALI     = "https://www.aliexpress.com/"
URL_YT      = "https://www.youtube.com/@%EC%9D%B4%EB%A7%A8/posts"
URL_TISTORY = "https://eman.tistory.com/manage/newpost/"

# -------------------------
# ALI 캡처 좌표
# -------------------------
ALI_CAP_X1, ALI_CAP_Y1 = 830, 700
ALI_CAP_X2, ALI_CAP_Y2 = 30, 240

OUTPUT_DIR  = Path("output")
OUTPUT_DIR.mkdir(exist_ok=True)
CAPTURE_DIR = OUTPUT_DIR / "captures"
CAPTURE_DIR.mkdir(parents=True, exist_ok=True)

# -------------------------
# 공용 함수
# -------------------------
def paste_text_at(x: int, y: int, text: str, click: bool = True, delay: float = 0.15):
    """click → delay(포커스 안정) → copy → paste"""
    if click:
        pyautogui.click(x, y)
        time.sleep(delay)
    pyperclip.copy(text)
    pyautogui.hotkey("ctrl", "v")


def get_screen_area():
    sw = ctypes.windll.user32.GetSystemMetrics(0)
    sh = ctypes.windll.user32.GetSystemMetrics(1)
    return 0, 0, sw, sh


def capture_by_diag_points(x1, y1, x2, y2, out_path: Path) -> bool:
    if not MSS_OK:
        raise RuntimeError("mss가 없습니다. pip install mss pillow")
    left   = min(x1, x2);  top    = min(y1, y2)
    right  = max(x1, x2);  bottom = max(y1, y2)
    monitor = {
        "left": int(left), "top": int(top),
        "width": max(1, right - left), "height": max(1, bottom - top)
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with mss.mss() as sct:
        img = sct.grab(monitor)
        mss.tools.to_png(img.rgb, img.size, output=str(out_path))
    return True


def read_urls_txt(path="urls.txt"):
    p = Path(path)
    if not p.exists():
        return []
    return [
        s for line in p.read_text(encoding="utf-8").splitlines()
        if (s := line.strip()) and not s.startswith("#")
    ]


# -------------------------
# 윈도우 / 크롬 핸들
# -------------------------
def get_exe_path_from_pid(pid: int) -> str:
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


def enum_visible_toplevel_windows():
    out = []
    def cb(hwnd, _):
        try:
            if not win32gui.IsWindowVisible(hwnd):
                return
            if win32gui.GetParent(hwnd) != 0:
                return
            out.append((hwnd, win32gui.GetWindowText(hwnd) or "", win32gui.GetClassName(hwnd) or ""))
        except Exception:
            pass
    win32gui.EnumWindows(cb, None)
    return out


def is_chrome_window(hwnd: int) -> bool:
    try:
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        return get_exe_path_from_pid(pid).lower().endswith(r"\chrome.exe")
    except Exception:
        return False


def get_chrome_hwnds() -> list[int]:
    return [h for h, _, _ in enum_visible_toplevel_windows() if is_chrome_window(h)]


def chrome_cmd_base(pos=None, size=None):
    cmd = [CHROME_EXE, f'--profile-directory={CHROME_PROFILE}', "--new-window"]
    if size:
        cmd.append(f"--window-size={int(size[0])},{int(size[1])}")
    if pos:
        cmd.append(f"--window-position={int(pos[0])},{int(pos[1])}")
    return cmd


def launch_chrome_tabs_and_get_hwnd(urls: list[str], pos=None, size=None, timeout=12.0):
    before = set(get_chrome_hwnds())
    subprocess.Popen(
        chrome_cmd_base(pos, size) + urls,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    deadline = time.time() + timeout
    while time.time() < deadline:
        new = list(set(get_chrome_hwnds()) - before)
        if new:
            # enum_visible로 z-order 정렬된 목록에서 첫 번째 매칭
            visible = [h for h, _, _ in enum_visible_toplevel_windows() if h in new]
            return visible[0] if visible else new[0]
        time.sleep(0.1)
    return None


def launch_chrome_and_get_hwnd(url: str, pos=None, size=None, timeout=12.0):
    return launch_chrome_tabs_and_get_hwnd([url], pos=pos, size=size, timeout=timeout)


def move_window(hwnd: int, x: int, y: int, w: int, h: int):
    win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
    time.sleep(0.03)
    win32gui.SetWindowPos(hwnd, None, x, y, w, h,
                          win32con.SWP_NOZORDER | win32con.SWP_NOACTIVATE)


def find_existing_vscode_hwnd():
    for hwnd, title, _ in enum_visible_toplevel_windows():
        t = (title or "").lower()
        if "visual studio code" in t or "vscode" in t:
            return hwnd
    return None


# -------------------------
# 레이아웃 실행 (4분할)
# -------------------------
def run_layout(open_ali_tabs=True):
    if not WIN32_OK:
        raise RuntimeError("pywin32가 필요합니다. pip install pywin32")

    L, T, R, B = get_screen_area()
    W, H       = R - L, B - T
    hw, hh     = W // 2, H // 2

    rects = {
        "ali":     (L,      T,   hw, hh),   # 좌상
        "yt":      (L + hw, T,   hw, hh),   # 우상
        "tistory": (L + hw, T + hh, hw, hh),# 우하
        "vscode":  (L,      T + hh, hw, hh),# 좌하
    }

    # ALI
    urls = read_urls_txt("urls.txt") if open_ali_tabs else []
    ali_urls = [URL_ALI, *urls] if urls else [URL_ALI]
    ali_hwnd = launch_chrome_tabs_and_get_hwnd(
        ali_urls, pos=rects["ali"][:2], size=rects["ali"][2:], timeout=15.0
    )

    yt_hwnd = launch_chrome_and_get_hwnd(
        URL_YT, pos=rects["yt"][:2], size=rects["yt"][2:], timeout=15.0
    )
    ti_hwnd = launch_chrome_and_get_hwnd(
        URL_TISTORY, pos=rects["tistory"][:2], size=rects["tistory"][2:], timeout=15.0
    )

    # VSCode
    vs_hwnd = find_existing_vscode_hwnd()
    if vs_hwnd is None:
        subprocess.Popen([VSCODE_EXE], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.time() + 10
        while time.time() < deadline and vs_hwnd is None:
            vs_hwnd = find_existing_vscode_hwnd()
            time.sleep(0.1)

    # 배치
    handles = {"ali": ali_hwnd, "yt": yt_hwnd, "tistory": ti_hwnd, "vscode": vs_hwnd}
    for key, hwnd in handles.items():
        if hwnd:
            move_window(hwnd, *rects[key])

    return handles


# =========================
# GUI
# =========================
class App(tk.Tk):
    # 좌표 구조 정의 — 이것이 source of truth
    # tistory: md_default (기본모드 클릭), md_markdown (마크다운모드 클릭), title, body
    # youtube: body
    COORD_SCHEMA = {
        "tistory": {
            "md_default":  "기본 모드 클릭",
            "md_markdown": "마크다운 모드 클릭",
            "title":       "제목",
            "body":        "본문",
        },
        "youtube": {
            "body": "본문",
        },
    }

    def __init__(self):
        super().__init__()
        self.title("Yeonwoo 올인원 GUI")
        self.geometry("900x620")
        self.minsize(900, 620)

        self.coords_path = DEFAULT_COORDS_PATH

        # 좌표 데이터 초기화 (schema 기준)
        self.data = {
            sec: {field: None for field in fields}
            for sec, fields in self.COORD_SCHEMA.items()
        }

        self.text_title = tk.StringVar(value="")
        self.delay     = tk.DoubleVar(value=0.2)

        self._running_mouse_watch = False

        # coord_labels: (section, field) → Label 위짓
        # coord_names:  (section, field) → 한글 이름 (파싱 불필요)
        self.coord_labels: dict[tuple[str, str], ttk.Label] = {}
        self.coord_names:  dict[tuple[str, str], str]       = {}

        self._build_ui()
        self._refresh_coord_labels()

    # ---------------- UI Build ----------------
    def _build_ui(self):
        # --- 상단 바: 마우스 좌표 + 딜레이 ---
        top = ttk.Frame(self)
        top.pack(fill="x", padx=10, pady=(10, 4))

        self.lbl_mouse = ttk.Label(top, text="마우스: x=?, y=?")
        self.lbl_mouse.pack(side="left")
        ttk.Button(top, text="1회 갱신", command=self.update_mouse_once).pack(side="left", padx=6)
        self.btn_watch = ttk.Button(top, text="실시간 ON", command=self.toggle_mouse_watch)
        self.btn_watch.pack(side="left", padx=6)

        ttk.Label(top, text="딜레이(초)").pack(side="right")
        ttk.Spinbox(top, from_=0.05, to=2.0, increment=0.05,
                    textvariable=self.delay, width=6).pack(side="right", padx=6)

        # --- 본문 영역: 좌(좌표) | 우(텍스트+실행) ---
        main = ttk.Frame(self)
        main.pack(fill="both", expand=True, padx=10, pady=4)

        left  = ttk.Frame(main)
        right = ttk.Frame(main)
        left.pack(side="left", fill="y", padx=(0, 8))
        right.pack(side="right", fill="both", expand=True)

        # ── 좌: 좌표 설정 ──
        lf = ttk.LabelFrame(left, text="좌표 설정")
        lf.pack(fill="y", expand=True)

        for sec, fields in self.COORD_SCHEMA.items():
            section_title = {"tistory": "티스토리", "youtube": "유튜브 게시물"}[sec]
            self._build_coord_section(lf, sec, section_title, list(fields.items()))
            if sec != list(self.COORD_SCHEMA.keys())[-1]:
                ttk.Separator(lf).pack(fill="x", pady=4)

        # ── 좌: 저장/불러오기 ──
        io = ttk.LabelFrame(left, text="저장 / 불러오기")
        io.pack(fill="x", pady=(6, 0))
        btn_row = ttk.Frame(io)
        btn_row.pack(fill="x", pady=4)
        ttk.Button(btn_row, text="불러오기",     command=self.load_coords).pack(side="left", padx=4)
        ttk.Button(btn_row, text="저장",         command=self.save_coords).pack(side="left", padx=4)
        ttk.Button(btn_row, text="다른 이름 저장", command=self.save_coords_as).pack(side="left", padx=4)
        self.lbl_file = ttk.Label(io, text=f"파일: {self.coords_path}")
        self.lbl_file.pack(fill="x", padx=4, pady=(0, 4))

        # ── 우: 텍스트 입력 ──
        tf = ttk.LabelFrame(right, text="붙여넣기 텍스트")
        tf.pack(fill="x")

        ttk.Label(tf, text="제목").pack(anchor="w", padx=10, pady=(8, 0))
        ttk.Entry(tf, textvariable=self.text_title).pack(fill="x", padx=10, pady=4)

        ttk.Label(tf, text="본문").pack(anchor="w", padx=10, pady=(4, 0))
        self.txt_body = tk.Text(tf, height=10, wrap="word")
        self.txt_body.pack(fill="both", expand=True, padx=10, pady=(0, 8))

        # ── 우: 실행 버튼 ──
        bf = ttk.LabelFrame(right, text="실행")
        bf.pack(fill="both", expand=True, pady=6)

        # row0: 레이아웃 / 캡처
        r0 = ttk.Frame(bf);  r0.pack(fill="x", padx=10, pady=4)
        ttk.Button(r0, text="레이아웃 실행(4분할)", command=self.btn_layout).pack(side="left", padx=4)
        ttk.Button(r0, text="ALI 캡처 저장",       command=self.btn_capture).pack(side="left", padx=4)

        # row1: 마크다운 전환 (2클릭)
        r1 = ttk.Frame(bf);  r1.pack(fill="x", padx=10, pady=4)
        ttk.Button(r1, text="마크다운 전환 (기본→마크다운, 2클릭)", command=self.btn_markdown_switch).pack(side="left", padx=4)

        # row2: 티스토리 개별 / 유튜브
        r2 = ttk.Frame(bf);  r2.pack(fill="x", padx=10, pady=4)
        ttk.Button(r2, text="티스토리: 제목", command=lambda: self.btn_paste("tistory", "title")).pack(side="left", padx=4)
        ttk.Button(r2, text="티스토리: 본문", command=lambda: self.btn_paste("tistory", "body")).pack(side="left", padx=4)
        ttk.Button(r2, text="유튜브: 본문",   command=lambda: self.btn_paste("youtube", "body")).pack(side="left", padx=4)

        # row3: 전체 실행
        r3 = ttk.Frame(bf);  r3.pack(fill="x", padx=10, pady=4)
        ttk.Button(r3, text="티스토리 전체 (마크다운 전환 → 제목 → 본문)", command=self.btn_tistory_all).pack(side="left", padx=4)

        # TIP
        tip = (
            "TIP\n"
            "• '3초 후 저장' 눌러놓고 마우스를 대상 위에 올려두면 좌표 저장됨\n"
            "• 마크다운 전환: 기본 모드 클릭 후 마크다운 모드 클릭 (총 2회)\n"
            "• FAILSAFE: 마우스를 좌상단 끝으로 올리면 자동 중단\n"
        )
        ttk.Label(bf, text=tip, justify="left").pack(anchor="w", padx=10, pady=(4, 8))

    def _build_coord_section(self, parent, section: str, title: str, fields: list[tuple[str, str]]):
        ttk.Label(parent, text=title, font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=8, pady=(8, 2))
        for f_key, f_name in fields:
            row = ttk.Frame(parent)
            row.pack(fill="x", padx=8, pady=2)

            lbl = ttk.Label(row, text=f"{f_name}: (미설정)", width=26)
            lbl.pack(side="left")

            self.coord_labels[(section, f_key)] = lbl
            self.coord_names[(section, f_key)]  = f_name   # ← 이름을 별도 저장

            ttk.Button(row, text="현재 저장",  command=lambda s=section, f=f_key: self.set_coord_now(s, f)).pack(side="left", padx=3)
            ttk.Button(row, text="3초 후 저장", command=lambda s=section, f=f_key: self.set_coord_delay(s, f, 3)).pack(side="left", padx=3)
            ttk.Button(row, text="지우기",      command=lambda s=section, f=f_key: self.clear_coord(s, f)).pack(side="left", padx=3)

    # ---------------- 마우스 좌표 표시 ----------------
    def update_mouse_once(self):
        x, y = pyautogui.position()
        self.lbl_mouse.config(text=f"마우스: x={x}, y={y}")

    def toggle_mouse_watch(self):
        self._running_mouse_watch = not self._running_mouse_watch
        self.btn_watch.config(text="실시간 OFF" if self._running_mouse_watch else "실시간 ON")
        if self._running_mouse_watch:
            self._mouse_loop()

    def _mouse_loop(self):
        if not self._running_mouse_watch:
            return
        self.update_mouse_once()
        self.after(80, self._mouse_loop)

    # ---------------- 좌표 ops ----------------
    def _refresh_coord_labels(self):
        for key, lbl in self.coord_labels.items():
            name = self.coord_names[key]           # 저장된 이름 사용 (파싱 안함)
            val  = self.data.get(key[0], {}).get(key[1])
            if isinstance(val, (list, tuple)) and len(val) == 2:
                lbl.config(text=f"{name}: ({val[0]}, {val[1]})")
            else:
                lbl.config(text=f"{name}: (미설정)")

    def set_coord_now(self, section, field):
        x, y = pyautogui.position()
        self.data[section][field] = [int(x), int(y)]
        self._refresh_coord_labels()

    def set_coord_delay(self, section, field, sec=3):
        def worker():
            time.sleep(sec)
            x, y = pyautogui.position()
            self.data[section][field] = [int(x), int(y)]
            self.after(0, self._refresh_coord_labels)   # 메인스레드로
        threading.Thread(target=worker, daemon=True).start()

    def clear_coord(self, section, field):
        self.data[section][field] = None
        self._refresh_coord_labels()

    # ---------------- 저장 / 불러오기 ----------------
    def load_coords(self):
        path = filedialog.askopenfilename(
            title="좌표 파일 불러오기",
            filetypes=[("JSON", "*.json"), ("All", "*.*")]
        )
        if not path:
            return
        try:
            obj = json.loads(Path(path).read_text(encoding="utf-8"))
            # schema 기준으로 누락 보정
            for sec, fields in self.COORD_SCHEMA.items():
                obj.setdefault(sec, {})
                for f in fields:
                    obj[sec].setdefault(f, None)
            self.data        = obj
            self.coords_path = Path(path)
            self.lbl_file.config(text=f"파일: {self.coords_path}")
            self._refresh_coord_labels()
        except Exception as e:
            messagebox.showerror("불러오기 실패", str(e))

    def save_coords(self):
        try:
            self.coords_path.write_text(
                json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            self.lbl_file.config(text=f"파일: {self.coords_path}")
            messagebox.showinfo("저장", f"저장 완료\n{self.coords_path}")
        except Exception as e:
            messagebox.showerror("저장 실패", str(e))

    def save_coords_as(self):
        path = filedialog.asksaveasfilename(
            title="다른 이름으로 저장",
            defaultextension=".json",
            filetypes=[("JSON", "*.json"), ("All", "*.*")]
        )
        if not path:
            return
        self.coords_path = Path(path)
        self.save_coords()

    # ---------------- 스레드 안전한 메시지 헬퍼 ----------------
    def _show_info(self, title, msg):
        self.after(0, lambda: messagebox.showinfo(title, msg))

    def _show_warn(self, title, msg):
        self.after(0, lambda: messagebox.showwarning(title, msg))

    def _show_error(self, title, msg):
        self.after(0, lambda: messagebox.showerror(title, msg))

    # ---------------- 좌표 유효성 체크 헬퍼 ----------------
    def _get_coord(self, section, field) -> list[int] | None:
        val = self.data.get(section, {}).get(field)
        if isinstance(val, (list, tuple)) and len(val) == 2:
            return [int(val[0]), int(val[1])]
        return None

    # ---------------- 버튼 핸들러 ----------------
    def btn_layout(self):
        def worker():
            try:
                run_layout(open_ali_tabs=True)
                self._show_info("완료", "레이아웃 배치 완료")
            except Exception as e:
                self._show_error("실패", str(e))
        threading.Thread(target=worker, daemon=True).start()

    def btn_capture(self):
        def worker():
            try:
                out = CAPTURE_DIR / "ali_capture.png"
                capture_by_diag_points(ALI_CAP_X1, ALI_CAP_Y1, ALI_CAP_X2, ALI_CAP_Y2, out)
                self._show_info("캡처", f"저장 완료\n{out}")
            except Exception as e:
                self._show_error("캡처 실패", str(e))
        threading.Thread(target=worker, daemon=True).start()

    def btn_markdown_switch(self):
        """기본 모드 클릭 → 잠깐 대기 → 마크다운 모드 클릭 (총 2회 클릭)"""
        coord1 = self._get_coord("tistory", "md_default")
        coord2 = self._get_coord("tistory", "md_markdown")
        if not coord1:
            self._show_warn("좌표 없음", "티스토리 '기본 모드 클릭' 좌표를 먼저 설정하세요.")
            return
        if not coord2:
            self._show_warn("좌표 없음", "티스토리 '마크다운 모드 클릭' 좌표를 먼저 설정하세요.")
            return

        delay = float(self.delay.get())

        def worker():
            try:
                # 1st click: 기본 모드 버튼
                pyautogui.click(*coord1)
                time.sleep(delay + 0.1)   # UI 반응 대기
                # 2nd click: 마크다운 모드 버튼
                pyautogui.click(*coord2)
                time.sleep(delay)
            except pyautogui.FailSafeException:
                self._show_warn("중단", "FAILSAFE 작동 — 좌상단으로 마우스 이동됨")
            except Exception as e:
                self._show_error("실패", str(e))
        threading.Thread(target=worker, daemon=True).start()

    def btn_paste(self, section, field):
        coord = self._get_coord(section, field)
        if not coord:
            name = self.coord_names.get((section, field), f"{section}.{field}")
            self._show_warn("좌표 없음", f"'{name}' 좌표를 먼저 설정하세요.")
            return

        text = self._get_text(field)
        if not text:
            self._show_warn("텍스트 없음", f"{field} 텍스트가 비어있습니다.")
            return

        delay = float(self.delay.get())

        def worker():
            try:
                paste_text_at(*coord, text, click=True, delay=delay)
            except pyautogui.FailSafeException:
                self._show_warn("중단", "FAILSAFE 작동 — 좌상단으로 마우스 이동됨")
            except Exception as e:
                self._show_error("실패", str(e))
        threading.Thread(target=worker, daemon=True).start()

    def btn_tistory_all(self):
        """마크다운 전환(2클릭) → 제목 붙여넣기 → 본문 붙여넣기"""
        coord_md1  = self._get_coord("tistory", "md_default")
        coord_md2  = self._get_coord("tistory", "md_markdown")
        coord_title = self._get_coord("tistory", "title")
        coord_body  = self._get_coord("tistory", "body")

        if not coord_md1:
            self._show_warn("좌표 없음", "티스토리 '기본 모드 클릭' 좌표를 먼저 설정하세요.");  return
        if not coord_md2:
            self._show_warn("좌표 없음", "티스토리 '마크다운 모드 클릭' 좌표를 먼저 설정하세요.");  return
        if not coord_title:
            self._show_warn("좌표 없음", "티스토리 '제목' 좌표를 먼저 설정하세요.");  return
        if not coord_body:
            self._show_warn("좌표 없음", "티스토리 '본문' 좌표를 먼저 설정하세요.");  return

        title = self._get_text("title")
        body  = self._get_text("body")
        if not title or not body:
            self._show_warn("텍스트 부족", "제목과 본문을 모두 입력해야 합니다.")
            return

        delay = float(self.delay.get())

        def worker():
            try:
                # 1) 마크다운 전환: 기본 모드 클릭
                pyautogui.click(*coord_md1)
                time.sleep(delay + 0.15)

                # 2) 마크다운 전환: 마크다운 모드 클릭
                pyautogui.click(*coord_md2)
                time.sleep(delay + 0.15)

                # 3) 제목 붙여넣기
                paste_text_at(*coord_title, title, click=True, delay=delay)
                time.sleep(0.2)

                # 4) 본문 붙여넣기
                paste_text_at(*coord_body, body, click=True, delay=delay)

            except pyautogui.FailSafeException:
                self._show_warn("중단", "FAILSAFE 작동 — 좌상단으로 마우스 이동됨")
            except Exception as e:
                self._show_error("실패", str(e))
        threading.Thread(target=worker, daemon=True).start()

    # ---------------- 텍스트 추출 ----------------
    def _get_text(self, field) -> str:
        if field == "title":
            return self.text_title.get().strip()
        if field == "body":
            return self.txt_body.get("1.0", "end").rstrip("\n")
        return ""


if __name__ == "__main__":
    app = App()
    app.mainloop()