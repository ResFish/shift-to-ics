import json
import os
import re
import sys
import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from google import genai
from PIL import Image
from PyQt5.QtWidgets import QApplication

load_dotenv()

TAIPEI_TZ = ZoneInfo("Asia/Taipei")
OFF_KEYWORDS = {"X", "OFF", "休", "排休", "例", "例休", "公", "公休", ""}


def get_app_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


CONFIG_PATH = os.path.join(get_app_dir(), "config.json")
SHIFTS_PATH = os.path.join(get_app_dir(), "shifts.json")


def load_config(path: str = CONFIG_PATH) -> dict:
    data = {"api_key": "", "target_name": ""}
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                saved = json.load(f)
            if isinstance(saved, dict):
                data["api_key"] = str(saved.get("api_key", "")).strip()
                data["target_name"] = str(saved.get("target_name", "")).strip()
        except (OSError, json.JSONDecodeError):
            pass

    if not data["api_key"]:
        data["api_key"] = os.getenv("GEMINI_API_KEY", "").strip()
    if not data["target_name"]:
        data["target_name"] = os.getenv("TARGET_NAME", "").strip()
    return data


def save_config(api_key: str, target_name: str = "", path: str = CONFIG_PATH) -> None:
    data = {
        "api_key": str(api_key or "").strip(),
        "target_name": str(target_name or "").strip(),
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def normalize_time(val: str) -> str:
    raw = str(val or "").strip().replace("：", ":")
    if not raw:
        return ""
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 4:
        return f"{digits[:2]}:{digits[2:]}"
    if len(digits) == 3:
        return f"0{digits[0]}:{digits[1:]}"
    if len(digits) in (1, 2):
        return f"{int(digits):02d}:00"
    return raw


def load_shifts(path: str = SHIFTS_PATH) -> dict:
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


def save_shifts(shifts_dict: dict, path: str = SHIFTS_PATH) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(shifts_dict, f, ensure_ascii=False, indent=2)


def parse_shift_time(code: str, shifts_dict: dict, ai_start: str = "", ai_end: str = ""):
    raw = str(code or "").strip()
    if raw.upper() in OFF_KEYWORDS:
        return "", "", False

    if raw in shifts_dict:
        return shifts_dict[raw][0], shifts_dict[raw][1], True

    m = re.match(r"^(\d{1,2})(?::?(\d{2}))?\s*[-~～]\s*(\d{1,2})(?::?(\d{2}))?$", raw)
    if m:
        sh, sm = int(m.group(1)), m.group(2) or "00"
        eh, em = int(m.group(3)), m.group(4) or "00"
        return f"{sh:02d}:{sm}", f"{eh:02d}:{em}", True

    if ai_start and ai_end:
        return ai_start.strip(), ai_end.strip(), True

    return "", "", True


def recognize_schedule(
    image_path: str,
    target_name: str,
    hint_year: int = None,
    hint_month: int = None,
    api_key: str = None,
) -> list:
    now = datetime.now()
    y = hint_year or now.year
    m = hint_month or now.month

    key = (api_key or "").strip() or load_config().get("api_key", "")
    if not key:
        raise ValueError("尚未設定 Gemini API Key，請先點擊右下角「API 設定」填入。")

    client = genai.Client(api_key=key)
    img = Image.open(image_path)

    prompt = f"""
這是一張排班表圖片，人名通常為電腦印刷，日期可能是手寫（如 1/1、1/2）或單獨數字（如 1、2、3）。
請找出「{target_name}」那一整列/整份班表（若整張圖只有一個人，就直接讀取全部日期）。

【日期與防漏規則（非常重要）】
1. 優先以圖片標題上的年份與月份為準（注意民國年，例如 116年 = 2027年）；若無明確標示，預設使用：{y}年{m}月。
2. 若日期為 M/D 格式（如 1/2、12/31），請直接使用該月份與日期；若只有數字 D（如 1、2、3），請套用預設或標題月份。
3. 請務必逐格輸出圖片中看得到的「每一天」（包含休假、x、X、空白格），絕對不可跳過任何日期！
4. 利用圖片上的星期（一～日）交叉核對，避免把潦草手寫數字看錯（例如 1 與 7、3 與 8）。

請回傳純 JSON 陣列（不要加任何其他說明文字）：
[
  {{"date": "2027-01-01", "weekday": "五", "code": "中", "start": "", "end": ""}},
  {{"date": "2027-01-02", "weekday": "六", "code": "x", "start": "", "end": ""}}
]
格式說明：
- date 統一轉成西元年 YYYY-MM-DD。
- code 完全保留格子內的文字；若格子全空請填 ""。
- 若格子內或圖例本身看得出明確時間（如 09:00-17:00、9-5、15-2130），填入 HH:MM 格式的 start 與 end；看不出來就留空字串 ""。
- 休假（如 x、X、休、OFF）時，start 與 end 留空字串 ""。
"""

    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=[img, prompt],
    )

    text = response.text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    rows = json.loads(text)

    valid_dates = []
    by_date = {}
    for row in rows:
        d = str(row.get("date", "")).strip()
        try:
            dt = datetime.strptime(d, "%Y-%m-%d").date()
            valid_dates.append(dt)
            by_date[d] = row
        except ValueError:
            continue

    if valid_dates:
        cur = min(valid_dates)
        end = max(valid_dates)
        filled = []
        while cur <= end:
            d_str = cur.strftime("%Y-%m-%d")
            if d_str in by_date:
                filled.append(by_date[d_str])
            else:
                filled.append({"date": d_str, "weekday": "", "code": "未辨識", "start": "", "end": ""})
            cur += timedelta(days=1)
        return filled

    return rows


def export_to_ics(events: list, output_path: str, title: str = "班") -> int:
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//ShiftToICS//TW",
        "CALSCALE:GREGORIAN",
    ]
    count = 0
    event_title = (title or "班").strip() or "班"

    for ev in sorted(events, key=lambda x: x.get("date", "")):
        if not ev.get("enabled") or not ev.get("start") or not ev.get("end"):
            continue
        s = normalize_time(ev["start"])
        e = normalize_time(ev["end"])
        try:
            dt_start = datetime.strptime(f"{ev['date']} {s}", "%Y-%m-%d %H:%M").replace(tzinfo=TAIPEI_TZ)
            dt_end = datetime.strptime(f"{ev['date']} {e}", "%Y-%m-%d %H:%M").replace(tzinfo=TAIPEI_TZ)
        except ValueError:
            continue

        if dt_end <= dt_start:
            dt_end += timedelta(days=1)

        lines.extend([
            "BEGIN:VEVENT",
            f"UID:{uuid.uuid4()}@shift2ics",
            f"SUMMARY:{event_title}",
            f"DTSTART;TZID=Asia/Taipei:{dt_start.strftime('%Y%m%dT%H%M%S')}",
            f"DTEND;TZID=Asia/Taipei:{dt_end.strftime('%Y%m%dT%H%M%S')}",
            "END:VEVENT",
        ])
        count += 1

    lines.append("END:VCALENDAR")

    with open(output_path, "w", encoding="utf-8", newline="") as f:
        f.write("\r\n".join(lines) + "\r\n")

    return count


if __name__ == "__main__":
    from ui import ShiftApp

    app = QApplication(sys.argv)
    window = ShiftApp()
    window.show()
    sys.exit(app.exec_())