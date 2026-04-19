import pyautogui
import time

print("Ctrl+C 누르면 종료됩니다.")

try:
    while True:
        x, y = pyautogui.position()
        print(f"\rX: {x:4d}  Y: {y:4d}", end="")
        time.sleep(0.05)
except KeyboardInterrupt:
    print("\n종료")
