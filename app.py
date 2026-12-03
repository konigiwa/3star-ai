import streamlit as st
import requests
import urllib3
from curl_cffi import requests as cffi_requests
import os
import re
import json
import random
import gspread
from google.oauth2.service_account import Credentials
from datetime import datetime, timedelta, timezone
from collections import Counter

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
st.set_page_config(page_title="3星彩 AI 全自動雙模式驗證系統", page_icon="🎯", layout="centered")

st.title("🎯 3星彩 AI 全自動雙模式驗證系統")
st.caption("開啟自動同步 • 雲端永久記憶 • 多期自動託管驗證 • 同期限合紅底標示")

# ==========================================
# 1. Google 試算表永久資料庫（批次防超載 & 歷史同步）
# ==========================================
@st.cache_resource
@st.cache_resource
def get_spreadsheet():
    scopes = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive"
    ]
    creds_dict = None
    # 1. 支援本地檔案（自動尋找 gcp_key.json 或你的服務帳戶 json）
    for fname in ["gcp_key.json", "ninth-botany-516314-f9-f655916cb665.json"]:
        if os.path.exists(fname):
            creds = Credentials.from_service_account_file(fname, scopes=scopes)
            return gspread.authorize(creds).open("3star_records")
    # 2. 支援 Streamlit Cloud Secrets 或環境變數
    if "GCP_JSON" in st.secrets:
        val = st.secrets["GCP_JSON"]
        creds_dict = json.loads(val) if isinstance(val, str) else dict(val)
    elif "GCP_JSON" in os.environ:
        creds_dict = json.loads(os.environ["GCP_JSON"])

    if creds_dict:
        creds = Credentials.from_service_account_info(creds_dict, scopes=scopes)
        return gspread.authorize(creds).open("3star_records")
    return None

def get_google_sheet():
    sb = get_spreadsheet()
    return sb.sheet1 if sb else None

@st.cache_data(ttl=15)
def load_sheet_snapshot():
    try:
        sheet = get_google_sheet()
        if sheet:
            all_vals = sheet.get_all_values()
            if not all_vals:
                return [], ""
            header = all_vals[0]
            auto_until = header[5].strip() if len(header) >= 6 else ""
            records = []
            for row in all_vals[1:]:
                if len(row) >= 4:
                    records.append({"time": row[0], "after_draw": row[1], "mode": row[2], "picks": row[3]})
                elif len(row) == 3:
                    records.append({"time": row[0], "after_draw": row[1], "mode": "🛡️ 低風險鎖尾模式", "picks": row[2]})
            return list(reversed(records)), auto_until
    except Exception:
        pass
    return [], ""

def save_records_batch(rows_list):
    try:
        sheet = get_google_sheet()
        if sheet and rows_list:
            sheet.append_rows(rows_list)
            load_sheet_snapshot.clear()
            return True
    except Exception as e:
        st.error(f"雲端存檔失敗：{e}")
    return False

def save_record(target_after_draw, mode_label, picks):
    now_str = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")
    picks_str = " 、 ".join(picks)
    return save_records_batch([[now_str, str(target_after_draw), mode_label, picks_str]])

def clear_records():
    try:
        sheet = get_google_sheet()
        if sheet:
            sheet.clear()
            sheet.append_row(["time", "after_draw", "mode", "picks"])
            load_sheet_snapshot.clear()
            return True
    except Exception as e:
        st.error(f"清空紀錄失敗：{e}")
    return False

def set_auto_until(date_str):
    try:
        sheet = get_google_sheet()
        if sheet:
            sheet.update("A1:F1", [["time", "after_draw", "mode", "picks", "auto_until", date_str]])
            load_sheet_snapshot.clear()
            return True
    except Exception as e:
        st.error(f"設定託管失敗：{e}")
    return False

@st.cache_data(ttl=60)
def load_cloud_history():
    try:
        sb = get_spreadsheet()
        if not sb:
            return {}
        try:
            ws = sb.worksheet("history")
        except Exception:
            ws = sb.add_worksheet(title="history", rows="2000", cols="2")
            ws.append_row(["period", "number"])
            return {}
        vals = ws.get_all_values()
        res = {}
        for row in vals[1:]:
            if len(row) >= 2 and len(row[1].strip()) == 3 and row[1].strip().isdigit():
                res[str(row[0]).strip()] = row[1].strip()
        return res
    except Exception:
        return {}

def append_cloud_history(new_items_list):
    try:
        sb = get_spreadsheet()
        if sb and new_items_list:
            ws = sb.worksheet("history")
            ws.append_rows(new_items_list)
            load_cloud_history.clear()
    except Exception:
        pass

def fetch_taiwan_lottery(months_to_fetch=36, silent=False):
    existing_records = {}
    if os.path.exists("data.txt"):
        with open("data.txt", "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if ":" in line:
                    p, n = line.split(":", 1)
                    if len(n) == 3 and n.isdigit():
                        existing_records[p] = n
    existing_records.update(load_cloud_history())

    actual_months = 2 if len(existing_records) >= 500 else months_to_fetch
    new_cloud_rows = []
    official_ok = False
    debug_msgs = []

    tw_tz = timezone(timedelta(hours=8))
    now = datetime.now(tw_tz)
    year, month = now.year, now.month
    progress_bar = st.progress(0) if not silent else None
    status_text = st.empty() if not silent else None

    api_url = "https://api.taiwanlottery.com/TLCAPIWeB/Lottery/3DResult"
    req_headers = {
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-TW,zh;q=0.9,en;q=0.8",
        "Referer": "https://www.taiwanlottery.com/",
        "Origin": "https://www.taiwanlottery.com"
    }

    # 通道 1：台灣彩券官方 API
    for idx in range(actual_months):
        month_str = f"{year}-{month:02d}"
        if status_text:
            status_text.text(f"正在連線台彩官方 API 檢查 {month_str}... ({idx+1}/{actual_months})")
        params = {"period": "", "month": month_str, "pageNum": 1, "pageSize": 50}
        try:
            res = cffi_requests.get(api_url, params=params, headers=req_headers, impersonate="chrome120", timeout=10)
            if res.status_code == 200 and res.text.strip():
                results = res.json().get("content", {}).get("lotto3DRes", [])
                if results:
                    official_ok = True
                for item in results:
                    period = str(item.get("period", "")).strip()
                    nums = item.get("drawNumberAppear", [])
                    if period and len(nums) == 3 and period not in existing_records:
                        num_str = "".join(str(n) for n in nums)
                        existing_records[period] = num_str
                        new_cloud_rows.append([period, num_str])
            else:
                debug_msgs.append(f"官方API狀態碼 {res.status_code}")
                break
        except Exception as e:
            debug_msgs.append(f"官方API連線受阻 ({type(e).__name__})")
            break

        if progress_bar:
            progress_bar.progress((idx + 1) / actual_months)
        month -= 1
        if month == 0:
            month = 12
            year -= 1

    # 通道 2：若官方 API 封鎖海外雲端 IP，自動切換至「第三方開獎網 + Google新聞 RSS」雙備援
    if not official_ok:
        if status_text:
            status_text.text("官方 API 受限，自動切換至雲端多源備援通道抓取...")
        found_pairs = []

        # 備援 A：第三方台灣彩券歷史開獎統計站（支援直接抓到完整期號與號碼）
        try:
            backup_urls = [
                "https://www.pilio.idv.tw/lto3d/list.asp",
                "https://www.lotto-8.com/listlto3D.asp"
            ]
            for b_url in backup_urls:
                r_b = cffi_requests.get(b_url, impersonate="chrome120", timeout=10)
                if r_b.status_code == 200:
                    r_b.encoding = "big5" if "pilio" in b_url else "utf-8"
                    # 匹配「115000291」期號與對應的 3 個開獎號碼
                    matches = re.findall(r'(11\d{7})[^\d]{1,80}(\d)\s*[,、\s]\s*(\d)\s*[,、\s]\s*(\d)', r_b.text)
                    if matches:
                        for p_str, d1, d2, d3 in matches:
                            num_3d = f"{d1}{d2}{d3}"
                            if p_str not in existing_records:
                                existing_records[p_str] = num_3d
                                new_cloud_rows.append([p_str, num_3d])
                        official_ok = True
                        break
        except Exception as e:
            debug_msgs.append(f"備援A異常: {e}")

        # 備援 B：Google 新聞 RSS（同時支援「3星彩」與「三星彩」）
        if not official_ok:
            try:
                g_rss = "https://news.google.com/rss/search?q=3星彩+開獎號碼&hl=zh-TW&gl=TW&ceid=TW:zh-Hant"
                r_g = requests.get(g_rss, headers={"User-Agent": "Mozilla/5.0"}, timeout=10)
                if r_g.status_code == 200:
                    titles = re.findall(r'<title>(.*?)</title>', r_g.text)
                    for t in titles[1:15]:
                        m_g = re.search(r'[3三]星彩[^0-9]{0,25}(\d)[、,\s]*(\d)[、,\s]*(\d)', t)
                        if m_g:
                            num_found = f"{m_g.group(1)}{m_g.group(2)}{m_g.group(3)}"
                            found_pairs = [num_found]
                            break
            except Exception as e:
                debug_msgs.append(f"備援B異常: {e}")

            if found_pairs:
                sorted_keys = sorted(existing_records.keys(), key=lambda x: int(x) if x.isdigit() else 0)
                max_p = int(sorted_keys[-1]) if sorted_keys and sorted_keys[-1].isdigit() else 115000000
                recent_vals = [existing_records[k] for k in sorted_keys[-3:]]
                for num_3d in found_pairs:
                    if not recent_vals or num_3d != recent_vals[-1]:
                        max_p += 1
                        p_str = str(max_p)
                        existing_records[p_str] = num_3d
                        new_cloud_rows.append([p_str, num_3d])

    if status_text:
        status_text.empty()
    if progress_bar:
        progress_bar.empty()

    if not silent and not new_cloud_rows and debug_msgs:
        st.info(f"ℹ️ 同步檢查完成，目前無新增期數（通道狀態：{' | '.join(debug_msgs)}）")

    sorted_periods = sorted(existing_records.keys(), key=lambda x: int(x) if x.isdigit() else 0)
    if sorted_periods:
        with open("data.txt", "w", encoding="utf-8") as f:
            for p in sorted_periods:
                f.write(f"{p}:{existing_records[p]}\n")
        if new_cloud_rows:
            append_cloud_history(new_cloud_rows)
            st.toast(f"⚡ 自動同步成功！新增 {len(new_cloud_rows)} 期最新開獎資料！")
        latest_info = f"第 {sorted_periods[-1]} 期：{existing_records[sorted_periods[-1]]}"
        return [existing_records[p] for p in sorted_periods], latest_info

    return [], ""

if "auto_synced_on_load" not in st.session_state:
    st.session_state.auto_synced_on_load = True
    fetch_taiwan_lottery(36, silent=True)

if st.button("🔄 立即連線同步最新開獎資料（開啟網頁亦會自動檢查）", use_container_width=True) or not os.path.exists("data.txt"):
    st.cache_data.clear()
    updated, latest_tag = fetch_taiwan_lottery(36, silent=False)
    if updated:
        st.success(f"同步完成！資料庫共累積 {len(updated)} 期（{latest_tag}）")
def load_data():
    records_map = {}
    if os.path.exists("data.txt"):
        with open("data.txt", "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if ":" in line:
                    p, n = line.split(":", 1)
                    p, n = p.strip(), n.strip()
                    if len(n) == 3 and n.isdigit():
                        records_map[p] = n

    cloud_hist = load_cloud_history()
    for p, n in cloud_hist.items():
        p, n = str(p).strip(), str(n).strip()
        if len(n) == 3 and n.isdigit():
            records_map[p] = n

    if not records_map:
        return []

    sorted_p = sorted(
        records_map.keys(),
        key=lambda x: (0, int(x)) if x.isdigit() else (1, x)
    )
    return [records_map[p] for p in sorted_p]

# 下面接著你原本的這幾行：
if "auto_synced_on_load" not in st.session_state:
    st.session_state.auto_synced_on_load = True
    fetch_taiwan_lottery(36, silent=True)

if st.button("🔄 立即連線同步最新開獎資料（開啟網頁亦會自動檢查）", use_container_width=True) or not os.path.exists("data.txt"):
    st.cache_data.clear()
    updated, latest_tag = fetch_taiwan_lottery(36, silent=False)
    if updated:
        st.success(f"同步完成！資料庫共累積 {len(updated)} 期（{latest_tag}）")

history_data = load_data()
if len(history_data) < 60:
    st.warning("目前資料不足，請點擊上方按鈕同步資料！")
    st.stop()

# ==========================================
# 2. 計算專業指標、頂部看板 & 🚦 進場紅綠燈偵測
# ==========================================
def get_missing_stats(data):
    missing = {}
    for d in range(10):
        d_str = str(d)
        count = 0
        for num in reversed(data):
            if d_str in num:
                break
            count += 1
        missing[d_str] = count
    return missing

def get_tail_missing(data):
    tail_miss = {}
    for d in range(10):
        d_str = str(d)
        count = 0
        for num in reversed(data):
            if num[2] == d_str:
                break
            count += 1
        tail_miss[d_str] = count
    return tail_miss

def check_entry_signal(data):
    tail_miss = get_tail_missing(data)
    max_tail_m = max(tail_miss.values())
    recent_sums = [sum(int(c) for c in num) for num in data[-3:]]
    extreme_sum = all(s <= 10 for s in recent_sums) or all(s >= 17 for s in recent_sums)
    if max_tail_m >= 16 or extreme_sum:
        reasons = []
        if max_tail_m >= 16:
            reasons.append(f"個位數極限遺漏達 {max_tail_m} 期")
        if extreme_sum:
            reasons.append(f"連3期和值偏態 {recent_sums}")
        return True, " ＋ ".join(reasons)
    return False, f"個位數最大遺漏 {max_tail_m} 期，處於正常隨機波動"

missing_dict = get_missing_stats(history_data)
tail_missing_dict = get_tail_missing(history_data)
max_tail_digit = max(tail_missing_dict, key=tail_missing_dict.get)
last_draw = history_data[-1]
is_green_light, signal_reason = check_entry_signal(history_data)

col1, col2, col3 = st.columns(3)
col1.metric("累積大數據總期數", f"{len(history_data)} 期")
col2.metric("最新開獎號碼", last_draw)
col3.metric("個位數最久未開", f"尾數 {max_tail_digit}", f"已連槓 {tail_missing_dict[max_tail_digit]} 期", delta_color="inverse")

if is_green_light:
    st.success(f"🟢 **本期進場訊號：亮綠燈（建議出手測試）** ｜ 觸發條件：{signal_reason}")
else:
    st.warning(f"🟡 **本期進場訊號：亮黃燈（建議觀望不買，省下本金）** ｜ 原因：{signal_reason}")

# ==========================================
# 3. 純數學馬可夫鏈條件機率選號引擎 & 台彩官方給獎判定
# ==========================================
def generate_picks(past_data, strategy, count=5, kill_digits=None):
    if kill_digits is None:
        kill_digits = []
    counts = Counter("".join(past_data))
    missing = get_missing_stats(past_data)
    prev_num = past_data[-1]
    
    related_digits = set()
    for ch in prev_num:
        d = int(ch)
        related_digits.update([str(d), str((d + 1) % 10), str((d - 1) % 10)])

    if strategy == "low_risk_tail":
        last_tail = prev_num[2]
        trans_counts = Counter()
        for idx in range(len(past_data) - 1):
            if past_data[idx][2] == last_tail:
                trans_counts[past_data[idx + 1][2]] += 1

        recent_tail_counts = Counter(num[2] for num in past_data[-30:])
        tail_scores = []
        for i in range(10):
            d_str = str(i)
            if d_str in kill_digits:
                continue
            markov_p = trans_counts.get(d_str, 0) / max(1, sum(trans_counts.values()))
            recent_p = recent_tail_counts.get(d_str, 0) / 30.0
            score = (markov_p * 0.6) + (recent_p * 0.4)
            tail_scores.append((score, d_str))

        tail_scores.sort(reverse=True)
        if len(tail_scores) < 2:
            return []
        best_tails = [tail_scores[0][1], tail_scores[1][1]]

        picks = []
        for t_digit in best_tails:
            co_ten = Counter(num[1] for num in past_data if num[2] == t_digit and num[1] not in kill_digits)
            co_hun = Counter(num[0] for num in past_data if num[2] == t_digit and num[0] not in kill_digits)
            best_ten = co_ten.most_common(1)[0][0] if co_ten else "0"
            best_hun = co_hun.most_common(1)[0][0] if co_hun else "0"
            picks.append(f"{best_hun}{best_ten}{t_digit}")
        return picks

    if strategy == "wheel_4":
        scores_4 = []
        for i in range(10):
            d_str = str(i)
            if d_str in kill_digits:
                continue
            bonus = 3 if d_str in related_digits else 0
            s = (missing[d_str] * 1.4) + counts.get(d_str, 0) + bonus
            scores_4.append((s, d_str))
        scores_4.sort(reverse=True)
        if len(scores_4) < 4:
            return []
        top4 = [d for _, d in scores_4[:4]]
        base_combos = [
            (top4[0], top4[1], top4[2]),
            (top4[0], top4[1], top4[3]),
            (top4[0], top4[2], top4[3]),
            (top4[1], top4[2], top4[3]),
            (top4[2], top4[0], top4[1]),
        ]
        return ["".join(c) for c in base_combos[:count]]

    pos_weights = [[], [], []]
    if strategy == "pos_exact":
        for pos in range(3):
            pos_chars = [num[pos] for num in past_data]
            pos_counts = Counter(pos_chars)
            for i in range(10):
                d_str = str(i)
                if d_str in kill_digits:
                    pos_weights[pos].append(0)
                else:
                    pos_weights[pos].append(pos_counts.get(d_str, 0) + (missing[d_str] * 0.8) + 1)
        if any(sum(w) == 0 for w in pos_weights):
            return []
    else:
        weights = []
        max_c = max(counts.values()) if counts else 1
        for i in range(10):
            d_str = str(i)
            if d_str in kill_digits:
                weights.append(0)
                continue
            c = counts.get(d_str, 0)
            m = missing[d_str]
            if strategy == "pro_combo":
                weights.append((m * 1.5) + c + 1)
            elif strategy == "hot":
                weights.append(c + 1)
            elif strategy == "cold":
                weights.append((max_c - c) + 1)
            else:
                weights.append(1)
        if sum(weights) == 0:
            return []

    picks = set()
    attempts = 0
    while len(picks) < count and attempts < 3000:
        attempts += 1
        if strategy == "pos_exact":
            d1 = random.choices("0123456789", weights=pos_weights[0], k=1)[0]
            d2 = random.choices("0123456789", weights=pos_weights[1], k=1)[0]
            d3 = random.choices("0123456789", weights=pos_weights[2], k=1)[0]
            digits = [d1, d2, d3]
        else:
            digits = random.choices("0123456789", weights=weights, k=3)

        num_str = "".join(digits)
        int_digits = [int(d) for d in digits]
        digit_sum = sum(int_digits)
        span = max(int_digits) - min(int_digits)

        if strategy != "random":
            if not (10 <= digit_sum <= 17) or len(set(digits)) != 3 or not (3 <= span <= 7):
                continue
            if strategy in ["pro_combo", "pos_exact"] and not any(d in related_digits for d in digits):
                continue
        picks.add(num_str)
    return list(picks)
def evaluate_ticket(pred, actual):
    if pred == actual:
        return 3, 5000, "壹獎 $5,000"
    elif pred[1:] == actual[1:]:
        return 2, 500, "貳獎 $500"
    elif pred[2] == actual[2]:
        return 1, 50, "參獎 $50"
    return 0, 0, ""

@st.cache_data(ttl=600)
def run_backtest(data):
    strategies = {
        "low_risk_tail": "🛡️ 低風險鎖尾派（只買2注 $50/期）",
        "wheel_4":       "🚦 紅綠燈 + 🎡 4碼輪盤派（綠燈才買5注）",
        "pos_exact":     "🎯 定位獨立精算派（期期買5注 $125）",
        "pro_combo":     "💎 高手綜合派（期期買5注 $125）",
        "random":        "🎲 純隨機對照組（期期買5注 $125）"
    }
    scores = {k: {"wins": 0, "plays": 0, "cost": 0, "prize": 0} for k in strategies}
    window_size = 50
    total_len = len(data)
    for i in range(window_size, total_len):
        past_50 = data[i - window_size : i]
        actual = data[i]
        green_ok, _ = check_entry_signal(past_50)
        for key in strategies:
            if key == "wheel_4" and not green_ok:
                continue
            picks = generate_picks(past_50, key, 5)
            scores[key]["plays"] += 1
            scores[key]["cost"] += len(picks) * 25
            period_prize = sum(evaluate_ticket(p, actual)[1] for p in picks)
            if period_prize > 0:
                scores[key]["wins"] += 1
                scores[key]["prize"] += period_prize
    best_k = max(strategies.keys(), key=lambda k: (scores[k]["prize"] / max(1, scores[k]["cost"])))
    return strategies, scores, best_k, total_len - window_size

strategies, scores, best_strategy, test_periods = run_backtest(history_data)

# ==========================================
# 4. 全自動多期託管驗證 & 手動選號區塊
# ==========================================
st.divider()
st.subheader("🤖 全自動多期託管驗證（沒空每天看也能自動追號對獎）")

tw_now = datetime.now(timezone(timedelta(hours=8)))
today_str = tw_now.strftime("%Y-%m-%d")
saved_records, auto_until_str = load_sheet_snapshot()

with st.container(border=True):
    if auto_until_str and auto_until_str >= today_str:
        st.success(f"🟢 **全自動託管運行中**：系統將自動追蹤雙模式並記錄至 **`{auto_until_str}`** 為止！")
    else:
        st.info("⚪ **目前為手動模式**：設定天數後，期間內每次更新開獎都會自動產生雙模式號碼並寫入對獎本。")

    c_auto1, c_auto2 = st.columns([3, 1])
    with c_auto1:
        auto_days = st.slider("設定自動更新、產生並記錄的持續天數：", min_value=1, max_value=30, value=7)
    with c_auto2:
        st.write("")
        if st.button("🚀 啟動自動託管", type="primary", use_container_width=True):
            target_end = (tw_now + timedelta(days=auto_days)).strftime("%Y-%m-%d")
            if set_auto_until(target_end):
                st.success(f"✅ 已設定全自動託管至 {target_end}！")
                st.rerun()

if auto_until_str and auto_until_str >= today_str and len(history_data) >= 55:
    existing_pairs = set((str(r.get("after_draw", "")).zfill(3), str(r.get("mode", "")).strip()) for r in saved_records)
    batch_to_add = []
    now_batch_str = tw_now.strftime("%Y-%m-%d %H:%M")
    for offset in range(4, -1, -1):
        idx_target = len(history_data) - 1 - offset
        if idx_target < 50:
            continue
        draw_code = history_data[idx_target]
        slice_50 = history_data[idx_target - 50 : idx_target + 1]
        for m_code, m_label in [("low_risk_tail", "🛡️ 低風險鎖尾模式"), (best_strategy, "🏆 資金回收率冠軍")]:
            if (draw_code, m_label) not in existing_pairs:
                auto_picks = generate_picks(slice_50, m_code, 5, [])
                if auto_picks:
                    batch_to_add.append([now_batch_str, str(draw_code), m_label, " 、 ".join(auto_picks)])
                    existing_pairs.add((draw_code, m_label))
    if batch_to_add and save_records_batch(batch_to_add):
        st.toast(f"🤖 自動託管已批次補齊 {len(batch_to_add)} 筆雙模式預測紀錄！")
        saved_records, _ = load_sheet_snapshot()

st.divider()
st.subheader("✂️ 步驟一：自訂殺號（手動模式可選）")
kill_list = st.multiselect("勾選排除不想買的數字（建議最多殺 3 個）：", options=[str(i) for i in range(10)], default=[])

st.subheader("✨ 步驟二：AI 推薦實戰注單（雙模式檢視與手動儲存）")
mode_opt_1 = "🛡️ 低風險鎖尾模式（每期只買 2 注 $50，中末1碼即回本）"
mode_opt_2 = f"🏆 大數據資金回收率冠軍（{strategies[best_strategy]}）"
mode_choice = st.radio("選擇要產生並驗證的模式：", options=[mode_opt_1, mode_opt_2], index=0)
is_tail_mode = (mode_choice == mode_opt_1)
active_strategy = "low_risk_tail" if is_tail_mode else best_strategy
short_mode_name = "🛡️ 低風險鎖尾模式" if is_tail_mode else "🏆 資金回收率冠軍"

if "current_picks" not in st.session_state or st.session_state.get("last_mode") != active_strategy or st.button("🎲 重新演算推薦號碼", use_container_width=True):
    st.session_state.current_picks = generate_picks(history_data[-50:], active_strategy, 5, kill_list)
    st.session_state.last_mode = active_strategy

picks_to_show = st.session_state.current_picks
if picks_to_show:
    cols = st.columns(len(picks_to_show))
    for idx, num in enumerate(picks_to_show):
        with cols[idx]:
            st.metric(label=f"第 {idx+1} 注 ($25)", value=num, delta=f"馬可夫鎖尾 {num[2]}", delta_color="off")
    if st.button(f"📌 手動儲存這組【{short_mode_name}】號碼進行驗證", use_container_width=True):
        if save_record(last_draw, short_mode_name, picks_to_show):
            st.success(f"✅ 已存入【{short_mode_name}】！")
            st.rerun()
# ==========================================
# 5. 同期限合下拉摺疊選單 & 任一相同數字紅底標示
# ==========================================
st.divider()
st.subheader("📒 未來期數實戰驗證追蹤本（同期限合摺疊 • 中獎紅底標示）")

if not saved_records:
    st.caption("目前雲端尚無驗證紀錄。啟動上方「🚀 啟動自動託管」後，系統會自動產生並記錄雙模式！")
else:
    stats_tracker = {
        "🛡️ 低風險鎖尾模式": {"tested": 0, "wins": 0, "cost": 0, "prize": 0},
        "🏆 資金回收率冠軍": {"tested": 0, "wins": 0, "cost": 0, "prize": 0}
    }
    draw_next_map = {history_data[i]: history_data[i + 1] for i in range(len(history_data) - 1)}

    grouped_periods = {}
    period_order = []
    for rec in saved_records:
        ad = str(rec.get("after_draw", "")).zfill(3)
        if ad not in grouped_periods:
            grouped_periods[ad] = []
            period_order.append(ad)
        grouped_periods[ad].append(rec)

        target_act = draw_next_map.get(ad, "")
        if target_act:
            rm = str(rec.get("mode", "🛡️ 低風險鎖尾模式")).strip()
            if rm not in stats_tracker:
                rm = "🛡️ 低風險鎖尾模式"
            nums_list = [n.strip().zfill(3) for n in str(rec.get("picks", "")).split("、") if n.strip()]
            stats_tracker[rm]["tested"] += 1
            stats_tracker[rm]["cost"] += len(nums_list) * 25
            p_sum = sum(evaluate_ticket(p, target_act)[1] for p in nums_list)
            if p_sum > 0:
                stats_tracker[rm]["wins"] += 1
                stats_tracker[rm]["prize"] += p_sum

    st.markdown("#### 📊 雙模式「未來期數」真實命中率累積統計")
    c_m1, c_m2 = st.columns(2)
    for col_box, m_key in zip([c_m1, c_m2], ["🛡️ 低風險鎖尾模式", "🏆 資金回收率冠軍"]):
        d = stats_tracker[m_key]
        rate = (d["wins"] / d["tested"] * 100) if d["tested"] > 0 else 0.0
        net_val = d["prize"] - d["cost"]
        with col_box:
            st.metric(
                label=f"{m_key}（已測 {d['tested']} 期）",
                value=f"命中率 {rate:.1f}% ({d['wins']}/{d['tested']})",
                delta=f"累計淨損益 ${net_val:+,} 元",
                delta_color="normal" if net_val >= 0 else "inverse"
            )

    st.markdown("#### 📋 逐期驗證明細（點擊展開同期限雙模式與紅底標示）")
    for ad in period_order[:15]:
        target_act = draw_next_map.get(ad, "")
        recs_in_period = grouped_periods[ad]
        period_total_prize = 0
        any_digit_match = False

        if target_act:
            for r in recs_in_period:
                for p in [n.strip().zfill(3) for n in str(r.get("picks", "")).split("、") if n.strip()]:
                    _, pr, _ = evaluate_ticket(p, target_act)
                    period_total_prize += pr
                    if any(p[k] == target_act[k] for k in range(3)):
                        any_digit_match = True

        if not target_act:
            exp_title = f"⏳ 【依據 {ad} 期後預測｜等待下一期開獎】（共 {len(recs_in_period)} 組模式）"
        elif period_total_prize > 0:
            st.markdown(
                f"<div style='background-color:#FF4B4B; color:white; padding:6px 12px; border-radius:6px 6px 0 0; font-weight:bold; margin-top:8px;'>"
                f"🎉 【當期中獎】開獎號碼：{target_act} ｜ 總領回獎金：${period_total_prize:,} 元（展開查看紅底中獎明細 ▾）</div>",
                unsafe_allow_html=True
            )
            exp_title = f"🔴 點擊展開查看【開獎 {target_act}】中獎模式與獎項明細"
        elif any_digit_match:
            exp_title = f"🟥 【開獎 {target_act}｜無領獎，但有對中相同位置數字】（點擊展開查看紅底標示）"
        else:
            exp_title = f"⚪ 【開獎 {target_act}｜未中獎】（依據 {ad} 期後預測）"

        with st.expander(exp_title, expanded=(period_total_prize > 0)):
            for r in recs_in_period:
                rm = str(r.get("mode", "🛡️ 低風險鎖尾模式")).strip()
                t_str = r.get("time", "")
                nums_list = [n.strip().zfill(3) for n in str(r.get("picks", "")).split("、") if n.strip()]
                badges_html = []
                for p in nums_list:
                    if not target_act:
                        badges_html.append(f"<span style='background:#f0f2f6; padding:3px 8px; border-radius:5px; margin-right:6px;'>{p}</span>")
                    else:
                        _, pr, desc = evaluate_ticket(p, target_act)
                        same_pos = [pos_name for k, pos_name in enumerate(["百", "十", "個"]) if p[k] == target_act[k]]
                        if pr > 0:
                            badges_html.append(
                                f"<span style='background:#FF4B4B; color:white; font-weight:bold; padding:4px 10px; border-radius:5px; margin-right:6px;'>"
                                f"🎯 {p}（{desc}）</span>"
                            )
                        elif same_pos:
                            badges_html.append(
                                f"<span style='background:#FFEBEB; color:#B80000; border:1px solid #FF4B4B; font-weight:bold; padding:3px 8px; border-radius:5px; margin-right:6px;'>"
                                f"{p}（中{''.join(same_pos)}位）</span>"
                            )
                        else:
                            badges_html.append(f"<span style='background:#f0f2f6; color:#666; padding:3px 8px; border-radius:5px; margin-right:6px;'>{p}</span>")
                st.markdown(f"**{rm}**（{t_str}）：<br>{''.join(badges_html)}", unsafe_allow_html=True)

    with st.expander("🗑️ 管理對獎紀錄（清空所有舊紀錄）"):
        confirm_clear = st.checkbox("我確定要永久清空 Google 試算表裡的所有對獎紀錄")
        if st.button("🚨 立即清空雲端紀錄", disabled=not confirm_clear):
            if clear_records():
                st.success("✅ 雲端對獎紀錄本已全部清空！")
                st.rerun()

# ==========================================
# 6. 歷史大數據資金回收率對決表 & 尾數遺漏圖
# ==========================================
st.divider()
st.subheader(f"🏆 過去 {test_periods} 期各大策略「歷史回測」對決表")
report_data = []
for k, name in strategies.items():
    plays = scores[k]["plays"]
    wins = scores[k]["wins"]
    cost = scores[k]["cost"]
    prize = scores[k]["prize"]
    win_rate = (wins / max(1, plays)) * 100
    roi = (prize / max(1, cost)) * 100
    report_data.append({
        "策略名稱": name,
        "出手期數": f"{plays} 期",
        "有獎命中率": f"{win_rate:.1f}%",
        "總成本": f"${cost:,}",
        "總獎金": f"${prize:,}",
        "資金回收率": f"{roi:.1f}%"
    })
st.table(report_data)

st.subheader("📊 0~9「個位數（尾數）」當前連槓遺漏期數圖")
st.bar_chart({f"尾數 {i}": tail_missing_dict[str(i)] for i in range(10)})
