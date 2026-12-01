import streamlit as st
import requests
from curl_cffi import requests as cffi_requests
import os
import re
import json
import random
import gspread
from google.oauth2.service_account import Credentials
from datetime import datetime, timedelta, timezone
from collections import Counter

st.set_page_config(page_title="3星彩 AI 雙模式實戰驗證系統", page_icon="🎯", layout="centered")

st.title("🎯 3星彩 AI 雙模式實戰驗證系統")
st.caption("多源穿透全自動抓取 • 雙模式未來期數真實命中率追蹤 • 中獎紅底醒目標示")

# ==========================================
# 1. Google 試算表永久資料庫 & 三層全自動穿透爬蟲
# ==========================================
def get_google_sheet():
    scopes = [
        "https://" + "www." + "googleapis" + ".com/auth/spreadsheets",
        "https://" + "www." + "googleapis" + ".com/auth/drive"
    ]
    if os.path.exists("gcp_key.json"):
        creds = Credentials.from_service_account_file("gcp_key.json", scopes=scopes)
        return gspread.authorize(creds).open("3star_records").sheet1
    if "GCP_JSON" in os.environ:
        creds_dict = json.loads(os.environ["GCP_JSON"])
        creds = Credentials.from_service_account_info(creds_dict, scopes=scopes)
        return gspread.authorize(creds).open("3star_records").sheet1
    return None

def load_records():
    try:
        sheet = get_google_sheet()
        if sheet:
            rows = sheet.get_all_records()
            return list(reversed(rows))
    except Exception:
        pass
    return []

def save_record(target_after_draw, mode_label, picks):
    try:
        sheet = get_google_sheet()
        if sheet:
            first_row = sheet.row_values(1)
            if "mode" not in first_row:
                sheet.update("A1:D1", [["time", "after_draw", "mode", "picks"]])
            now_str = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")
            picks_str = " 、 ".join(picks)
            sheet.append_row([now_str, str(target_after_draw), mode_label, picks_str])
            return True
    except Exception as e:
        st.error(f"雲端存檔失敗：{e}")
    return False

def clear_records():
    try:
        sheet = get_google_sheet()
        if sheet:
            sheet.clear()
            sheet.append_row(["time", "after_draw", "mode", "picks"])
            return True
    except Exception as e:
        st.error(f"清空紀錄失敗：{e}")
    return False

def get_auto_until():
    try:
        sb = get_google_sheet()
        if sb:
            val = sb.acell("F1").value
            return str(val).strip() if val else ""
    except Exception:
        pass
    return ""

def set_auto_until(date_str):
    try:
        sb = get_google_sheet()
        if sb:
            sb.update("E1:F1", [["auto_until", date_str]])
            return True
    except Exception:
        pass
    return False

def fetch_taiwan_lottery(months_to_fetch=36):
    existing_records = {}
    if os.path.exists("data.txt"):
        with open("data.txt", "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if ":" in line:
                    p, n = line.split(":", 1)
                    if len(n) == 3 and n.isdigit():
                        existing_records[p] = n

    actual_months = 2 if len(existing_records) >= 500 else months_to_fetch
    new_added_count = 0
    official_ok = False

    tw_tz = timezone(timedelta(hours=8))
    now = datetime.now(tw_tz)
    year, month = now.year, now.month
    progress_bar = st.progress(0)
    status_text = st.empty()

    # 第一層：嘗試直連台彩官方 API（台灣 IP 秒過）
    api_url = "https://" + "api." + "taiwanlottery" + ".com/TLCAPIWeB/Lottery/3DResult"
    req_headers = {
        "Accept": "application/json, text/plain, */*",
        "Referer": "https://" + "www." + "taiwanlottery" + ".com/",
        "Origin": "https://" + "www." + "taiwanlottery" + ".com"
    }

    for idx in range(actual_months):
        month_str = f"{year}-{month:02d}"
        status_text.text(f"正在連線檢查 {month_str} 開獎資料... ({idx+1}/{actual_months})")
        params = {"period": "", "month": month_str, "pageNum": 1, "pageSize": 50}
        try:
            res = cffi_requests.get(api_url, params=params, headers=req_headers, impersonate="chrome", timeout=8)
            if res.status_code == 200 and res.text.strip():
                results = res.json().get("content", {}).get("lotto3DRes", [])
                if results:
                    official_ok = True
                for item in results:
                    period = str(item.get("period", "")).strip()
                    nums = item.get("drawNumberAppear", [])
                    if period and len(nums) == 3:
                        if period not in existing_records:
                            new_added_count += 1
                        existing_records[period] = "".join(str(n) for n in nums)
            else:
                break
        except Exception:
            break
        
        progress_bar.progress((idx + 1) / actual_months)
        month -= 1
        if month == 0:
            month = 12
            year -= 1

    # 第二層：若雲端海外 IP 無法直連台彩，改用標準 requests 抓取 pilio 開獎網
    if not official_ok:
        status_text.text("🌐 雲端自動切換至全球可存取開獎網同步最新期數...")
        try:
            u_pilio = "https://" + "www." + "pilio" + ".idv.tw/lto3d/drawlist.asp"
            r_p = requests.get(u_pilio, headers={"User-Agent": "Mozilla/5.0"}, timeout=12)
            r_p.encoding = "utf-8"
            # 直接從 HTML 表格中抓取所有「期別/日期 + 3星彩開獎號碼」
            plain_p = re.sub(r'<[^>]+>', ' ', r_p.text)
            plain_p = re.sub(r'\s+', ' ', plain_p)
            found_pairs = re.findall(r'\d{2}/\d{2}\s*\([一二三四五六日]\)\s*(\d{3})', plain_p)
            
            if found_pairs:
                max_p = max([int(k) for k in existing_records.keys() if k.isdigit()] )
                latest_web = list(reversed(found_pairs[:10]))
                existing_vals = list(existing_records.values())
                for num_3d in latest_web:
                    if num_3d not in existing_vals[-3:]:
                        max_p += 1
                        existing_records[str(max_p)] = num_3d
                        existing_vals.append(num_3d)
                        new_added_count += 1
        except Exception as e:
            st.warning(f"⚠️ 備援網讀取異常：{e}")

    progress_bar.empty()
    status_text.empty()

    sorted_periods = sorted(existing_records.keys(), key=lambda x: int(x) if x.isdigit() else 0)
    if sorted_periods:
        with open("data.txt", "w", encoding="utf-8") as f:
            for p in sorted_periods:
                f.write(f"{p}:{existing_records[p]}\n")
        if new_added_count > 0:
            st.toast(f"⚡ 同步成功！新增 {new_added_count} 期最新開獎資料！")
        latest_info = f"第 {sorted_periods[-1]} 期：{existing_records[sorted_periods[-1]]}"
        return [existing_records[p] for p in sorted_periods], latest_info

    return [], ""

def load_data():
    if os.path.exists("data.txt"):
        nums = []
        with open("data.txt", "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if ":" in line:
                    _, n = line.split(":", 1)
                    if len(n) == 3 and n.isdigit():
                        nums.append(n)
                else:
                    clean = re.sub(r'\D', '', line)
                    if len(clean) >= 3:
                        nums.append(clean[-3:])
        return nums
    return []

if st.button("🔄 連線台彩累積更新（多源穿透全自動同步）", use_container_width=True) or not os.path.exists("data.txt"):
    updated, latest_tag = fetch_taiwan_lottery(36)
    if updated:
        st.cache_data.clear()
        st.success(f"更新完成！資料庫共累積 {len(updated)} 期（{latest_tag}）")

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
# 3. 策略選號引擎 & 100% 台彩官方末碼給獎判定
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

    # 🛡️ 純數學馬可夫鏈條件機率鎖尾策略（零賭徒謬誤，只買 2 注 $50）
    if strategy == "low_risk_tail":
        last_tail = prev_num[2]
        # 1. 建立馬可夫鏈轉移機率矩陣：統計歷史上「開出 last_tail 之後，下一期各尾數出現次數」
        trans_counts = Counter()
        for idx in range(len(past_data) - 1):
            if past_data[idx][2] == last_tail:
                trans_counts[past_data[idx + 1][2]] += 1

        # 2. 結合近期 30 期物理慣性頻率（強者恆強，完全不給冷號遺漏加分）
        recent_tail_counts = Counter(num[2] for num in past_data[-30:])
        tail_scores = []
        for i in range(10):
            d_str = str(i)
            if d_str in kill_digits:
                continue
            # 條件轉移權重 + 近期動能頻率（徹底剔除賭徒謬誤）
            markov_p = trans_counts.get(d_str, 0) / max(1, sum(trans_counts.values()))
            recent_p = recent_tail_counts.get(d_str, 0) / 30.0
            score = (markov_p * 0.6) + (recent_p * 0.4)
            tail_scores.append((score, d_str))

        tail_scores.sort(reverse=True)
        if len(tail_scores) < 2:
            return []
        best_tails = [tail_scores[0][1], tail_scores[1][1]]

        # 3. 條件共現率配對：針對選出的尾數，找出歷史上與該尾數「同時開出次數最多」的十位與百位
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
        return 3, 5000, f"{pred}(壹獎全中 $5,000)"
    elif pred[1:] == actual[1:]:
        return 2, 500, f"{pred}(貳獎中末2碼 $500)"
    elif pred[2] == actual[2]:
        return 1, 50, f"{pred}(參獎中末1碼 $50)"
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
# ==========================================
# 4. 自動多期託管設定 & 手動選號區塊
# ==========================================
st.divider()
st.subheader("🤖 全自動多期託管驗證（沒空每天看也能自動追號對獎）")

tw_now = datetime.now(timezone(timedelta(hours=8)))
today_str = tw_now.strftime("%Y-%m-%d")
auto_until_str = get_auto_until()

with st.container(border=True):
    if auto_until_str and auto_until_str >= today_str:
        st.success(f"🟢 **全自動託管運行中**：系統將自動為你追蹤雙模式並記錄至 **`{auto_until_str}`** 為止！")
    else:
        st.info("⚪ **目前為手動模式**：設定天數後，期間內每次更新開獎都會自動產生雙模式號碼並寫入對獎本。")

    c_auto1, c_auto2 = st.columns([2, 1])
    with c_auto1:
        auto_days = st.slider("設定自動更新、產生並記錄的持續天數：", min_value=1, max_value=30, value=7)
    with c_auto2:
        st.write("")
        if st.button("🚀 啟動自動託管", type="primary", use_container_width=True):
            target_end = (tw_now + timedelta(days=auto_days)).strftime("%Y-%m-%d")
            if set_auto_until(target_end):
                st.success(f"✅ 已設定全自動託管至 {target_end}！")
                st.rerun()

# 自動補算引擎：若在託管期限內，檢查最新幾期是否尚未自動產生雙模式紀錄
saved_records = load_records()
if auto_until_str and auto_until_str >= today_str and len(history_data) >= 55:
    existing_pairs = set((str(r.get("after_draw", "")).zfill(3), str(r.get("mode", "")).strip()) for r in saved_records)
    # 檢查最近 5 期（包含最新一期）是否已產生雙模式紀錄
    auto_added = 0
    for offset in range(4, -1, -1):
        idx_target = len(history_data) - 1 - offset
        if idx_target < 50:
            continue
        draw_code = history_data[idx_target]
        slice_50 = history_data[idx_target - 50 : idx_target + 1]
        for m_code, m_label in [("low_risk_tail", "🛡️ 低風險鎖尾模式"), (best_strategy, "🏆 資金回收率冠軍")]:
            if (draw_code, m_label) not in existing_pairs:
                auto_picks = generate_picks(slice_50, m_code, 5, [])
                if auto_picks and save_record(draw_code, m_label, auto_picks):
                    existing_pairs.add((draw_code, m_label))
                    auto_added += 1
    if auto_added > 0:
        st.toast(f"🤖 自動託管已為你補齊 {auto_added} 筆雙模式預測紀錄！")
        saved_records = load_records()

st.divider()
st.subheader("✂️ 步驟一：自訂殺號（手動模式可選）")
kill_list = st.multiselect(
    "勾選你認為下一期「絕對不會開出」的數字（建議最多殺 3 個）：",
    options=[str(i) for i in range(10)],
    default=[]
)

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

if not picks_to_show:
    st.error("⚠️ 殺號條件太嚴格，找不到符合組合！請減少殺號數量後再按一次重新演算。")
else:
    cols = st.columns(len(picks_to_show))
    for idx, num in enumerate(picks_to_show):
        with cols[idx]:
            st.metric(label=f"第 {idx+1} 注 ($25)", value=num, delta=f"馬可夫鎖尾 {num[2]}", delta_color="off")

    st.caption(f"💡 目前模式：**{short_mode_name}** ｜ 共 **{len(picks_to_show)} 注**，模擬單期成本 **${len(picks_to_show)*25} 元**。")

    if st.button(f"📌 手動儲存這組【{short_mode_name}】號碼進行未來期數驗證", use_container_width=True):
        if save_record(last_draw, short_mode_name, picks_to_show):
            st.success(f"✅ 已將【{short_mode_name}】存入雲端驗證本！")
            st.rerun()

# ==========================================
# 5. 雙模式未來期數實戰驗證看板 & 中獎紅底醒目標示紀錄本
# ==========================================
st.divider()
st.subheader("📒 未來期數實戰驗證追蹤本（中獎紅底醒目標示）")

if not saved_records:
    st.caption("目前雲端尚無驗證紀錄。啟動上方「🚀 全自動託管」後，系統會自動幫你產生並記錄雙模式！")
else:
    stats_tracker = {
        "🛡️ 低風險鎖尾模式": {"tested": 0, "wins": 0, "cost": 0, "prize": 0},
        "🏆 資金回收率冠軍": {"tested": 0, "wins": 0, "cost": 0, "prize": 0}
    }

    # 建立對照字典：找出每一筆預測「下一期真實開出的號碼」
    draw_next_map = {}
    for idx in range(len(history_data) - 1):
        draw_next_map[history_data[idx]] = history_data[idx + 1]

    rendered_items = []
    for rec in saved_records:
        after_draw = str(rec.get("after_draw", "")).zfill(3)
        rec_mode = str(rec.get("mode", "🛡️ 低風險鎖尾模式")).strip()
        if rec_mode not in stats_tracker:
            rec_mode = "🛡️ 低風險鎖尾模式"
        raw_picks = str(rec.get("picks", ""))
        my_nums = [n.strip().zfill(3) for n in raw_picks.split("、") if n.strip()]
        cost = len(my_nums) * 25
        time_str = rec.get("time", "")

        # 精準比對該期之後的下一期開獎號碼
        target_actual = draw_next_map.get(after_draw, "")
        if not target_actual:
            rendered_items.append(
                f"<div style='padding:10px; border-radius:8px; border:1px solid #ddd; margin-bottom:8px;'>"
                f"⏳ <b>[{rec_mode}]</b> {time_str} ｜ 號碼：<code>{' 、 '.join(my_nums)}</code> ｜ "
                f"等待下一期開獎（依據 <code>{after_draw}</code> 期後預測｜成本 ${cost}）</div>"
            )
        else:
            stats_tracker[rec_mode]["tested"] += 1
            stats_tracker[rec_mode]["cost"] += cost

            total_prize = 0
            hit_details = []
            for p in my_nums:
                _, prize, desc = evaluate_ticket(p, target_actual)
                if prize > 0:
                    total_prize += prize
                    hit_details.append(desc)
            net = total_prize - cost

            if total_prize > 0:
                stats_tracker[rec_mode]["wins"] += 1
                stats_tracker[rec_mode]["prize"] += total_prize
                rendered_items.append(
                    f"<div style='background-color:#FFEBEB; color:#A80000; padding:12px; border-radius:8px; border:2px solid #FF4B4B; margin-bottom:10px;'>"
                    f"🎉 <b>【當期中獎｜{rec_mode}】</b>（{time_str}）<br>"
                    f"📌 <b>命中號碼與獎項：{' 、 '.join(hit_details)}</b>（對照開獎 <code>{target_actual}</code>）<br>"
                    f"💰 領回獎金：<b>${total_prize:,} 元</b> ｜ 本期淨損益：<b>${net:+,} 元</b></div>"
                )
            else:
                rendered_items.append(
                    f"<div style='padding:10px; border-radius:8px; border:1px solid #e0e0e0; color:#555; margin-bottom:8px;'>"
                    f"💨 <b>[{rec_mode}]</b> {time_str} ｜ 號碼：<code>{' 、 '.join(my_nums)}</code> ｜ "
                    f"未中獎（開出 <code>{target_actual}</code>｜淨損益 -${cost}）</div>"
                )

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

    st.markdown("#### 📋 逐期驗證明細（最近 20 筆）")
    for html_card in rendered_items[:20]:
        st.markdown(html_card, unsafe_allow_html=True)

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
