import streamlit as st
import urllib3
import requests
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
st.caption("低風險鎖尾 vs 資金回收冠軍 • 未來期數真實命中率追蹤 • 中獎紅底醒目標示")

# ==========================================
# 1. Google 試算表永久資料庫 & 台灣時區精準爬蟲
# ==========================================
def get_google_sheet():
    if "GCP_JSON" in os.environ:
        creds_dict = json.loads(os.environ["GCP_JSON"])
        scopes = ["https://www.googleapis." + "com/auth/spreadsheets", "https://www.googleapis." + "com/auth/drive"]
        creds = Credentials.from_service_account_info(creds_dict, scopes=scopes)
        client = gspread.authorize(creds)
        return client.open("3star_records").sheet1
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

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

def fetch_taiwan_lottery(months_to_fetch=36):
    existing_records = {}
    legacy_nums = []
    if os.path.exists("data.txt"):
        with open("data.txt", "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if ":" in line:
                    p, n = line.split(":", 1)
                    if len(n) == 3 and n.isdigit():
                        existing_records[p] = n
                else:
                    clean = re.sub(r'\D', '', line)
                    if len(clean) == 3:
                        legacy_nums.append(clean)

    # 通道 A：嘗試連線台彩官方 API（加上完整瀏覽器標頭）
    part1 = "https://" + "api."
    part2 = "taiwanlottery" + ".com/"
    part3 = "TLCAPIWeB/Lottery/" + "3DResult"
    api_url = part1 + part2 + part3
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "application/json, text/plain, */*",
        "Referer": "https://www.taiwanlottery.com/",
        "Origin": "https://www." + "taiwanlottery.com"
    }

    actual_months = 2 if len(existing_records) >= 500 else months_to_fetch
    new_added_count = 0
    api_blocked = False

    tw_tz = timezone(timedelta(hours=8))
    now = datetime.now(tw_tz)
    year, month = now.year, now.month
    progress_bar = st.progress(0)
    status_text = st.empty()

    for idx in range(actual_months):
        month_str = f"{year}-{month:02d}"
        status_text.text(f"正在連線檢查 {month_str} 開獎資料... ({idx+1}/{actual_months})")
        params = {"period": "", "month": month_str, "pageNum": 1, "pageSize": 50}
        try:
            res = requests.get(api_url, params=params, headers=headers, timeout=8)
            if res.status_code == 200 and res.text.strip():
                results = res.json().get("content", {}).get("lotto3DRes", [])
                for item in results:
                    period = str(item.get("period", "")).strip()
                    nums = item.get("drawNumberAppear", [])
                    if period and len(nums) == 3:
                        if period not in existing_records:
                            new_added_count += 1
                        existing_records[period] = "".join(str(n) for n in nums)
            else:
                api_blocked = True
                break
        except Exception:
            api_blocked = True
            break
        
        progress_bar.progress((idx + 1) / actual_months)
        month -= 1
        if month == 0:
            month = 12
            year -= 1

    # 通道 B：若雲端海外 IP 被台彩官方擋住，自動切換至不擋海外 IP 的備援開獎資料庫
    if api_blocked:
        status_text.text("🌐 偵測到海外雲端 IP 限制，正在從備援開獎資料庫同步...")
        web_nums = []
        
        # 備援來源 1：pilio 樂透統計網（直接清除所有 HTML 標籤後抓「日期 + 3位數」）
        try:
            u1 = "https://www." + "pilio.idv.tw/" + "lto3d/list.asp"
            r1 = requests.get(u1, headers={"User-Agent": "Mozilla/5.0"}, timeout=10, verify=False)
            r1.encoding = "big5"
            plain1 = re.sub(r'<[^>]+>', ' ', r1.text)
            plain1 = re.sub(r'\s+', ' ', plain1)
            # 尋找格式如「12/01 26(二) 095」或「12/01 ... 095..」
            matches1 = re.findall(r'\b\d{2}/\d{2}\b[^0-9]{1,15}(\d{3})\b', plain1)
            if matches1:
                web_nums = list(reversed(matches1))
        except Exception:
            pass

        # 備援來源 2：若來源 1 格式不符，自動切換至 539/3星彩即時開獎網
        if not web_nums:
            try:
                u2 = "https://www.lotto-8.com/listlto3d.asp"
                r2 = requests.get(u2, headers={"User-Agent": "Mozilla/5.0"}, timeout=10, verify=False)
                r2.encoding = "utf-8"
                plain2 = re.sub(r'<[^>]+>', ' ', r2.text)
                plain2 = re.sub(r'\s+', ' ', plain2)
                matches2 = re.findall(r'\b202\d/\d{2}/\d{2}\b[^0-9]{1,15}(\d{3})\b', plain2)
                if matches2:
                    web_nums = list(reversed(matches2))
            except Exception:
                pass

        if web_nums:
            base_list = [existing_records[p] for p in sorted(existing_records.keys(), key=lambda x: int(x) if x.isdigit() else 0)] if existing_records else legacy_nums
            for num_3d in web_nums[-10:]:
                if not base_list or num_3d != base_list[-1]:
                    if num_3d not in base_list[-2:]:
                        base_list.append(num_3d)
                        new_added_count += 1
            
            with open("data.txt", "w", encoding="utf-8") as f:
                for n in base_list:
                    f.write(n + "\n")
            progress_bar.empty()
            status_text.empty()
            if new_added_count > 0:
                st.toast(f"⚡ 備援通道同步成功！新增 {new_added_count} 期最新號碼（最新：{base_list[-1]}）")
            return base_list, f"備援網最新：{base_list[-1]}"
        else:
            st.warning("⚠️ 備援開獎網暫時無回應，目前顯示本地最新紀錄")

    progress_bar.empty()
    status_text.empty()

    sorted_periods = sorted(existing_records.keys(), key=lambda x: int(x) if x.isdigit() else 0)
    if sorted_periods:
        with open("data.txt", "w", encoding="utf-8") as f:
            for p in sorted_periods:
                f.write(f"{p}:{existing_records[p]}\n")
        if new_added_count > 0:
            st.toast(f"⚡ 成功抓到 {new_added_count} 期最新開獎資料！")
        latest_info = f"第 {sorted_periods[-1]} 期：{existing_records[sorted_periods[-1]]}"
        return [existing_records[p] for p in sorted_periods], latest_info

    return legacy_nums, f"本地最新：{legacy_nums[-1]}" if legacy_nums else ""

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

if st.button("🔄 連線台彩累積更新（雙通道防封鎖同步）", use_container_width=True) or not os.path.exists("data.txt"):
    updated, latest_tag = fetch_taiwan_lottery(36)
    if updated:
        st.cache_data.clear()
        st.success(f"更新完成！資料庫共累積 {len(updated)} 期（{latest_tag}）")

history_data = load_data()
if len(history_data) < 60:
    st.warning("目前資料不足，請點擊上方按鈕抓取台彩歷史資料！")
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

    if strategy == "low_risk_tail":
        tail_miss = get_tail_missing(past_data)
        tail_counts = Counter(num[2] for num in past_data[-30:])
        tail_scores = []
        for i in range(10):
            d_str = str(i)
            if d_str in kill_digits:
                continue
            s = (tail_miss[d_str] * 1.5) + (tail_counts.get(d_str, 0) * 1.2)
            tail_scores.append((s, d_str))
        tail_scores.sort(reverse=True)
        if len(tail_scores) < 2:
            return []
        best_tails = [tail_scores[0][1], tail_scores[1][1]]

        hun_top = [d for d, _ in Counter(num[0] for num in past_data[-50:]).most_common(5) if d not in kill_digits]
        ten_top = [d for d, _ in Counter(num[1] for num in past_data[-50:]).most_common(5) if d not in kill_digits]
        if not hun_top or not ten_top:
            return []

        picks = []
        for idx, t_digit in enumerate(best_tails):
            h_d = hun_top[idx % len(hun_top)]
            t_d = ten_top[idx % len(ten_top)]
            picks.append(f"{h_d}{t_d}{t_digit}")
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
# 4. 殺號設定與最新推薦號碼區塊（雙模式切換與儲存）
# ==========================================
st.divider()
st.subheader("✂️ 步驟一：自訂殺號（可選，排除不想買的數字）")
kill_list = st.multiselect(
    "勾選你認為下一期「絕對不會開出」的數字（建議最多殺 3 個）：",
    options=[str(i) for i in range(10)],
    default=[]
)

st.subheader("✨ 步驟二：AI 推薦實戰注單（雙模式未來期數驗證）")
mode_opt_1 = "🛡️ 低風險鎖尾模式（每期只買 2 注 $50，中末1碼即回本）"
mode_opt_2 = f"🏆 大數據資金回收率冠軍（{strategies[best_strategy]}）"

mode_choice = st.radio("選擇要產生並驗證的模式：", options=[mode_opt_1, mode_opt_2], index=0)
is_tail_mode = (mode_choice == mode_opt_1)
active_strategy = "low_risk_tail" if is_tail_mode else best_strategy
short_mode_name = "🛡️ 低風險鎖尾模式" if is_tail_mode else "🏆 資金回收率冠軍"

if "current_picks" not in st.session_state or st.session_state.get("last_mode") != active_strategy or st.button("🎲 重新演算推薦號碼", type="primary", use_container_width=True):
    st.session_state.current_picks = generate_picks(history_data[-50:], active_strategy, 5, kill_list)
    st.session_state.last_mode = active_strategy

picks_to_show = st.session_state.current_picks

if not picks_to_show:
    st.error("⚠️ 殺號條件太嚴格，找不到符合組合！請減少殺號數量後再按一次重新演算。")
else:
    cols = st.columns(len(picks_to_show))
    for idx, num in enumerate(picks_to_show):
        with cols[idx]:
            st.metric(label=f"第 {idx+1} 注 ($25)", value=num, delta=f"鎖定尾數 {num[2]}", delta_color="off")

    st.caption(f"💡 目前模式：**{short_mode_name}** ｜ 共 **{len(picks_to_show)} 注**，模擬單期成本 **${len(picks_to_show)*25} 元**。")

    if st.button(f"📌 儲存這組【{short_mode_name}】號碼進行未來期數驗證", use_container_width=True):
        if save_record(last_draw, short_mode_name, picks_to_show):
            st.success(f"✅ 已將【{short_mode_name}】存入雲端驗證本！等下一期開獎更新後會自動比對並標記紅底。")

# ==========================================
# 5. 雙模式未來期數實戰驗證看板 & 中獎紅底醒目標示紀錄本
# ==========================================
st.divider()
st.subheader("📒 未來期數實戰驗證追蹤本（中獎紅底醒目標示）")
saved_records = load_records()

if not saved_records:
    st.caption("目前雲端尚無驗證紀錄。建議兩種模式各按一次「📌 儲存」同步追蹤未來每一期的真實命中率！")
else:
    # 統計兩種模式在「已開獎的未來期數」中之真實命中率與損益
    stats_tracker = {
        "🛡️ 低風險鎖尾模式": {"tested": 0, "wins": 0, "cost": 0, "prize": 0},
        "🏆 資金回收率冠軍": {"tested": 0, "wins": 0, "cost": 0, "prize": 0}
    }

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

        if after_draw == last_draw:
            # 尚未開獎（等待下一期）
            rendered_items.append(
                f"<div style='padding:10px; border-radius:8px; border:1px solid #ddd; margin-bottom:8px;'>"
                f"⏳ <b>[{rec_mode}]</b> {time_str} ｜ 號碼：<code>{' 、 '.join(my_nums)}</code> ｜ "
                f"等待下一期開獎（依據 <code>{after_draw}</code> 期後預測｜成本 ${cost}）</div>"
            )
        else:
            # 已開獎，計入未來期數驗證統計
            stats_tracker[rec_mode]["tested"] += 1
            stats_tracker[rec_mode]["cost"] += cost

            total_prize = 0
            hit_details = []
            for p in my_nums:
                _, prize, desc = evaluate_ticket(p, last_draw)
                if prize > 0:
                    total_prize += prize
                    hit_details.append(desc)
            net = total_prize - cost

            if total_prize > 0:
                stats_tracker[rec_mode]["wins"] += 1
                stats_tracker[rec_mode]["prize"] += total_prize
                # 中獎使用醒目紅底框標示，並清楚註記中哪個模式與號碼！
                rendered_items.append(
                    f"<div style='background-color:#FFEBEB; color:#A80000; padding:12px; border-radius:8px; border:2px solid #FF4B4B; margin-bottom:10px;'>"
                    f"🎉 <b>【當期中獎｜{rec_mode}】</b>（{time_str}）<br>"
                    f"📌 <b>命中號碼與獎項：{' 、 '.join(hit_details)}</b>（對照開獎 <code>{last_draw}</code>）<br>"
                    f"💰 領回獎金：<b>${total_prize:,} 元</b> ｜ 本期淨損益：<b>${net:+,} 元</b></div>"
                )
            else:
                rendered_items.append(
                    f"<div style='padding:10px; border-radius:8px; border:1px solid #e0e0e0; color:#555; margin-bottom:8px;'>"
                    f"💨 <b>[{rec_mode}]</b> {time_str} ｜ 號碼：<code>{' 、 '.join(my_nums)}</code> ｜ "
                    f"未中獎（開出 <code>{last_draw}</code>｜淨損益 -${cost}）</div>"
                )

    # 顯示雙模式未來期數真實命中率對比看板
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

    st.markdown("#### 📋 逐期驗證明細（最近 15 筆）")
    for html_card in rendered_items[:15]:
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
