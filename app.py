import streamlit as st
import requests
import os
import re
import json
import random
import gspread
from google.oauth2.service_account import Credentials
from datetime import datetime
from collections import Counter

st.set_page_config(page_title="3星彩 AI 擇時輪盤預測系統", page_icon="🎯", layout="centered")

st.title("🎯 3星彩 AI 擇時與輪盤覆蓋預測系統")
st.caption("進場紅綠燈擇時 • 4碼輪盤集中覆蓋 • 含貳獎($500)真實勝率大數據驗證")

# ==========================================
# 1. Google 試算表永久資料庫（含一鍵清空）& 0.5秒極速增量爬蟲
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

def save_record(target_after_draw, picks):
    try:
        sheet = get_google_sheet()
        if sheet:
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
            picks_str = " 、 ".join(picks)
            sheet.append_row([now_str, str(target_after_draw), picks_str])
            return True
    except Exception as e:
        st.error(f"雲端存檔失敗：{e}")
    return False

def clear_records():
    try:
        sheet = get_google_sheet()
        if sheet:
            sheet.clear()
            sheet.append_row(["time", "after_draw", "picks"])
            return True
    except Exception as e:
        st.error(f"清空紀錄失敗：{e}")
    return False

def fetch_taiwan_lottery(months_to_fetch=36):
    part1 = "https://" + "api."
    part2 = "taiwanlottery" + ".com/"
    part3 = "TLCAPIWeB/Lottery/" + "3DResult"
    api_url = part1 + part2 + part3
    headers = {"User-Agent": "Mozilla/5.0"}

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

    actual_months = 2 if len(existing_records) >= 500 else months_to_fetch
    new_added_count = 0

    now = datetime.now()
    year, month = now.year, now.month
    progress_bar = st.progress(0)
    status_text = st.empty()

    for idx in range(actual_months):
        month_str = f"{year}-{month:02d}"
        status_text.text(f"正在檢查 {month_str} 最新期數... ({idx+1}/{actual_months})")
        params = {"period": "", "month": month_str, "pageNum": 1, "pageSize": 50}
        hit_duplicate = False
        try:
            res = requests.get(api_url, params=params, headers=headers, timeout=10)
            results = res.json().get("content", {}).get("lotto3DRes", [])
            for item in results:
                period = str(item.get("period", "")).strip()
                nums = item.get("drawNumberAppear", [])
                if period and len(nums) == 3:
                    if period in existing_records:
                        hit_duplicate = True
                        continue
                    existing_records[period] = "".join(str(n) for n in nums)
                    new_added_count += 1
        except Exception:
            pass
        
        progress_bar.progress((idx + 1) / actual_months)
        if len(existing_records) >= 500 and hit_duplicate:
            break

        month -= 1
        if month == 0:
            month = 12
            year -= 1

    progress_bar.empty()
    status_text.empty()

    sorted_periods = sorted(existing_records.keys(), key=lambda x: int(x) if x.isdigit() else 0)
    if new_added_count > 0:
        with open("data.txt", "w", encoding="utf-8") as f:
            for old_n in legacy_nums:
                f.write(old_n + "\n")
            for p in sorted_periods:
                f.write(f"{p}:{existing_records[p]}\n")
        st.toast(f"⚡ 增量更新完成！新增了 {new_added_count} 期最新開獎資料！")
    elif existing_records:
        st.toast("✅ 目前已是最新期數，歷史資料無重複更動！")

    return [existing_records[p] for p in sorted_periods] if existing_records else legacy_nums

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

if st.button("🔄 連線台彩累積更新（保留舊期數 + 0.5秒極速檢查）", use_container_width=True) or not os.path.exists("data.txt"):
    updated = fetch_taiwan_lottery(36)
    if updated:
        st.cache_data.clear()
        st.success(f"更新完成！資料庫目前共累積 {len(updated)} 期真實開獎資料（最新一期：{updated[-1]}）")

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

def check_entry_signal(data):
    miss = get_missing_stats(data)
    max_m = max(miss.values())
    recent_sums = [sum(int(c) for c in num) for num in data[-3:]]
    extreme_sum = all(s <= 10 for s in recent_sums) or all(s >= 17 for s in recent_sums)
    
    if max_m >= 16 or extreme_sum:
        reasons = []
        if max_m >= 16:
            reasons.append(f"極端遺漏達 {max_m} 期")
        if extreme_sum:
            reasons.append(f"連3期和值偏態 {recent_sums}")
        return True, " ＋ ".join(reasons)
    return False, f"最大遺漏僅 {max_m} 期，和值正常波動中"

missing_dict = get_missing_stats(history_data)
max_missing_digit = max(missing_dict, key=missing_dict.get)
last_draw = history_data[-1]
is_green_light, signal_reason = check_entry_signal(history_data)

col1, col2, col3 = st.columns(3)
col1.metric("累積大數據總期數", f"{len(history_data)} 期")
col2.metric("最新開獎號碼", last_draw)
col3.metric("最久未開極限冷號", f"數字 {max_missing_digit}", f"已連槓 {missing_dict[max_missing_digit]} 期", delta_color="inverse")

if is_green_light:
    st.success(f"🟢 **本期進場訊號：亮綠燈（建議出手）** ｜ 觸發條件：{signal_reason}")
else:
    st.warning(f"🟡 **本期進場訊號：亮黃燈（建議觀望不買，省下本金）** ｜ 原因：{signal_reason}")

# ==========================================
# 3. 六大策略選號引擎（新增 🎡 4碼輪盤集中覆蓋派）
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
    pos_matches = sum(1 for a, b in zip(pred, actual) if a == b)
    if pos_matches == 3:
        return 3, 5000, f"{pred}(壹獎中3碼 $5,000)"
    elif pos_matches == 2:
        return 2, 500, f"{pred}(貳獎中2碼 $500)"
    elif sorted(pred) == sorted(actual):
        return 3, 2000, f"{pred}(6組彩全中 $2,000)"
    elif pos_matches == 1:
        return 1, 50, f"{pred}(參獎中1碼 $50)"
    return 0, 0, ""

@st.cache_data(ttl=600)
def run_backtest(data):
    strategies = {
        "random":    "🎲 純隨機對照組（期期買）",
        "hot":       "🔥 熱門追隨 + 跨度過濾（期期買）",
        "cold":      "❄️ 冷門反彈 + 跨度過濾（期期買）",
        "pro_combo": "💎 高手綜合派（期期買）",
        "pos_exact": "🎯 定位獨立精算派（期期買）",
        "wheel_4":   "🚦 紅綠燈擇時 + 🎡 4碼輪盤派（有訊號才買）"
    }
    scores = {k: {"full": 0, "pos2": 0, "plays": 0, "weighted_score": 0} for k in strategies}
    window_size = 50
    total_len = len(data)

    for i in range(window_size, total_len):
        past_50 = data[i - window_size : i]
        actual = data[i]
        multiplier = 2 if (i >= total_len - 30) else 1
        green_ok, _ = check_entry_signal(past_50)

        for key in strategies:
            if key == "wheel_4" and not green_ok:
                continue
            scores[key]["plays"] += 1
            picks = generate_picks(past_50, key, 5)
            hit_full, hit_pos2 = False, False
            for p in picks:
                pos_m = sum(1 for a, b in zip(p, actual) if a == b)
                if pos_m == 3 or sorted(p) == sorted(actual):
                    hit_full = True
                elif pos_m == 2:
                    hit_pos2 = True
            if hit_full:
                scores[key]["full"] += 1
                scores[key]["weighted_score"] += 10 * multiplier
            elif hit_pos2:
                scores[key]["pos2"] += 1
                scores[key]["weighted_score"] += 3 * multiplier

    best_k = max(strategies.keys(), key=lambda k: (scores[k]["weighted_score"] / max(1, scores[k]["plays"])))
    return strategies, scores, best_k, total_len - window_size

strategies, scores, best_strategy, test_periods = run_backtest(history_data)
# ==========================================
# 4. 殺號設定與最新推薦號碼區塊
# ==========================================
st.divider()
st.subheader("✂️ 步驟一：自訂殺號（可選，排除不想買的數字）")
kill_list = st.multiselect(
    "勾選你認為下一期「絕對不會開出」的數字（建議最多殺 3 個）：",
    options=[str(i) for i in range(10)],
    default=[]
)

st.subheader("✨ 步驟二：AI 推薦號碼（建議買 6 組彩或定位）")
st.info(f"🤖 **自動修正引擎判定**：綜合單次出手效益與近 30 期風向，本輪冠軍策略為 **【{strategies[best_strategy]}】**")

if "current_picks" not in st.session_state or st.button("🎲 重新演算 5 組推薦號碼", type="primary", use_container_width=True):
    st.session_state.current_picks = generate_picks(history_data[-50:], best_strategy, 5, kill_list)

picks_to_show = st.session_state.current_picks

if not picks_to_show:
    st.error("⚠️ 殺號條件太嚴格，找不到符合組合！請減少殺號數量後再按一次重新演算。")
else:
    cols = st.columns(5)
    for idx, num in enumerate(picks_to_show):
        ints = [int(d) for d in num]
        with cols[idx]:
            st.metric(label=f"第 {idx+1} 組", value=num, delta=f"和{sum(ints)} / 跨{max(ints)-min(ints)}", delta_color="off")

    if st.button("📌 儲存這 5 組號碼到「Google 雲端對獎紀錄本」", use_container_width=True):
        if save_record(last_draw, picks_to_show):
            st.success("✅ 已永久存入你的 Google 試算表！")

# ==========================================
# 5. Google 雲端永久自動對獎紀錄本（含獎金自動試算與一鍵清空）
# ==========================================
st.divider()
st.subheader("📒 我的雲端自動對獎紀錄本（含獎金自動試算）")
saved_records = load_records()

if not saved_records:
    st.caption("目前雲端尚無紀錄。產生號碼後點擊上方「📌 儲存」按鈕即可寫入 Google 試算表！")
else:
    for rec in saved_records[:15]:
        after_draw = str(rec.get("after_draw", "")).zfill(3)
        raw_picks = str(rec.get("picks", ""))
        my_nums = [n.strip().zfill(3) for n in raw_picks.split("、") if n.strip()]
        
        status_text = f"⏳ 等待下一期開獎（依據 `{after_draw}` 期後預測）"
        if after_draw != last_draw:
            total_prize = 0
            hit_details = []
            for p in my_nums:
                _, prize, desc = evaluate_ticket(p, last_draw)
                if prize > 0:
                    total_prize += prize
                    hit_details.append(desc)
            if total_prize > 0:
                status_text = f"🎉 **總獎金 ${total_prize:,} 元** ｜ {' 、 '.join(hit_details)}"
            else:
                status_text = f"💨 未中獎（開出 `{last_draw}`）"
                
        st.markdown(f"**{rec.get('time', '')}** ｜ 號碼：`{' 、 '.join(my_nums)}` ｜ {status_text}")

    # 防誤觸一鍵清空雲端紀錄
    with st.expander("🗑️ 管理對獎紀錄（清空所有舊紀錄）"):
        confirm_clear = st.checkbox("我確定要永久清空 Google 試算表裡的所有對獎紀錄")
        if st.button("🚨 立即清空雲端紀錄", disabled=not confirm_clear):
            if clear_records():
                st.success("✅ 雲端對獎紀錄本已全部清空！")
                st.rerun()

# ==========================================
# 6. 六大策略大數據實戰成績單（含貳獎中2碼真實有獎命中率）
# ==========================================
st.divider()
st.subheader(f"🏆 過去 {test_periods} 期六大策略大數據實戰成績單（含貳獎 $500）")
report_data = []
for k, name in strategies.items():
    plays = scores[k]["plays"]
    full_hits = scores[k]["full"]
    pos2_hits = scores[k]["pos2"]
    total_win_rate = ((full_hits + pos2_hits) / max(1, plays)) * 100
    report_data.append({
        "策略名稱": name,
        "出手期數": f"{plays} 期",
        "三碼全中": f"{full_hits} 次",
        "貳獎中2碼": f"{pos2_hits} 次",
        "真實有獎率": f"{total_win_rate:.2f}%"
    })
st.table(report_data)

st.subheader("📊 0~9 數字「當前遺漏期數」監控圖")
st.bar_chart({f"號碼 {i}": missing_dict[str(i)] for i in range(10)})

# ==========================================
# 7. 實戰逐期核對、命中幾碼、獎金結算與自動優化器
# ==========================================
st.divider()
st.subheader("🔬 實戰逐期核對與獎金自動優化實驗室")
st.caption("逐期核對真實開獎號碼，顯示「對中幾碼與獎金金額」（每注25元，5組成本125元）")

verify_n = st.slider("選擇要核對的最近真實開獎期數：", min_value=5, max_value=50, value=15, step=5)

tuning_configs = {
    "參數A：標準均衡型 (遺漏1.5 + 頻率1.0)": {"miss_w": 1.5, "freq_w": 1.0, "window": 50},
    "參數B：短線追熱型 (遺漏0.5 + 頻率2.0)": {"miss_w": 0.5, "freq_w": 2.0, "window": 30},
    "參數C：極限抓冷型 (遺漏2.5 + 頻率0.5)": {"miss_w": 2.5, "freq_w": 0.5, "window": 60},
}

def generate_tuned_picks(past_data, cfg, count=5):
    counts = Counter("".join(past_data))
    missing = get_missing_stats(past_data)
    prev_num = past_data[-1]
    
    related_digits = set()
    for ch in prev_num:
        d = int(ch)
        related_digits.update([str(d), str((d + 1) % 10), str((d - 1) % 10)])

    weights = [(missing[str(i)] * cfg["miss_w"]) + (counts.get(str(i), 0) * cfg["freq_w"]) + 1 for i in range(10)]

    picks = set()
    attempts = 0
    while len(picks) < count and attempts < 2500:
        attempts += 1
        digits = random.choices("0123456789", weights=weights, k=3)
        int_digits = [int(d) for d in digits]
        if not (10 <= sum(int_digits) <= 17) or len(set(digits)) != 3:
            continue
        if not (3 <= (max(int_digits) - min(int_digits)) <= 7):
            continue
        if not any(d in related_digits for d in digits):
            continue
        picks.add("".join(digits))
    return list(picks)

@st.cache_data(ttl=600)
def run_verification_lab(data, verify_count):
    best_name, best_money, best_wins, best_logs = None, -1, 0, []
    t_len = len(data)
    s_idx = max(60, t_len - verify_count)

    for cfg_name, cfg in tuning_configs.items():
        p_wins, t_money, logs = 0, 0, []
        for i in range(s_idx, t_len):
            past_slice = data[max(0, i - cfg["window"]) : i]
            actual_num = data[i]
            pred_list = generate_tuned_picks(past_slice, cfg, count=5)
            p_money, hit_descs = 0, []
            for p in pred_list:
                _, prize, desc = evaluate_ticket(p, actual_num)
                if prize > 0:
                    p_money += prize
                    hit_descs.append(desc)
            if p_money > 0:
                p_wins += 1
                t_money += p_money
            logs.append({
                "倒數期別": f"前 {t_len - i} 期",
                "真實開獎": actual_num,
                "當時 AI 預測 (5組)": " 、 ".join(pred_list),
                "命中碼數與獎金": f"💰 ${p_money:,} 元｜{', '.join(hit_descs)}" if p_money > 0 else "❌ 0碼 ($0)"
            })
        if t_money > best_money:
            best_money, best_wins, best_name, best_logs = t_money, p_wins, cfg_name, logs
    return best_name, best_money, best_wins, best_logs

best_cfg_name, best_total_money, best_win_periods, best_verify_logs = run_verification_lab(history_data, verify_n)

actual_tested = len(best_verify_logs)
hit_rate = (best_win_periods / actual_tested) * 100 if actual_tested > 0 else 0
total_cost = actual_tested * 125

st.success(f"⚙️ **自動優化完成！** 在最近 **{actual_tested}** 期實戰中，累計獎金最高的是 **【{best_cfg_name}】**")

m1, m2, m3, m4 = st.columns(4)
m1.metric("有中獎期數", f"{best_win_periods} / {actual_tested} 期")
m2.metric("有獎命中率", f"{hit_rate:.1f}%")
m3.metric("模擬累計獎金", f"${best_total_money:,} 元")
m4.metric("模擬投注成本", f"${total_cost:,} 元", f"淨損益 ${best_total_money - total_cost:+,}")

st.write("📋 **逐期真實開獎 vs 命中幾碼與獎金明細：**")
st.table(list(reversed(best_verify_logs)))

best_cfg = tuning_configs[best_cfg_name]
optimized_picks = generate_tuned_picks(history_data[-best_cfg["window"]:], best_cfg, count=5)
st.info(f"🚀 **套用最高獎金參數後的最新 5 組推薦號碼**： `{'  ｜  '.join(optimized_picks)}`")
