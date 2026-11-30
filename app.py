import streamlit as st
import requests
import os
import re
import json
import random
from datetime import datetime
from collections import Counter

st.set_page_config(page_title="3星彩 AI 專業預測系統", page_icon="🎯", layout="centered")

st.title("🎯 3星彩 AI 專業多維度預測系統")
st.caption("台彩官方 API • 跨度/重碼/遺漏過濾 • 殺號與自動對獎系統")

# ==========================================
# 1. 資料讀寫模組（開獎歷史 + 對獎紀錄本）
# ==========================================
def fetch_taiwan_lottery():
    part1 = "https://" + "api."
    part2 = "taiwanlottery" + ".com/"
    part3 = "TLCAPIWeB/Lottery/" + "3DResult"
    api_url = part1 + part2 + part3
    headers = {"User-Agent": "Mozilla/5.0"}

    all_numbers = []
    now = datetime.now()
    year, month = now.year, now.month

    for _ in range(12):
        month_str = f"{year}-{month:02d}"
        params = {"period": "", "month": month_str, "pageNum": 1, "pageSize": 50}
        try:
            res = requests.get(api_url, params=params, headers=headers, timeout=10)
            results = res.json().get("content", {}).get("lotto3DRes", [])
            month_nums = ["".join(str(n) for n in item["drawNumberAppear"]) for item in results if len(item.get("drawNumberAppear", [])) == 3]
            month_nums.reverse()
            all_numbers = month_nums + all_numbers
        except Exception:
            pass
        month -= 1
        if month == 0:
            month = 12
            year -= 1

    if all_numbers:
        with open("data.txt", "w", encoding="utf-8") as f:
            for num in all_numbers:
                f.write(num + "\n")
    return all_numbers

def load_data():
    if os.path.exists("data.txt"):
        with open("data.txt", "r", encoding="utf-8") as f:
            return [re.sub(r'\D', '', line)[-3:] for line in f if len(re.sub(r'\D', '', line)) >= 3]
    return []

# 讀寫對獎紀錄本 (records.json)
def load_records():
    if os.path.exists("records.json"):
        with open("records.json", "r", encoding="utf-8") as f:
            return json.load(f)
    return []

def save_record(target_after_draw, picks):
    records = load_records()
    records.insert(0, {
        "time": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "after_draw": target_after_draw,
        "picks": picks
    })
    with open("records.json", "w", encoding="utf-8") as f:
        json.dump(records[:20], f, ensure_ascii=False, indent=2)  # 最多保留最近20筆

# 頂部更新按鈕（若雲端首次啟動無資料也會自動抓取）
if st.button("🔄 立即連線台彩更新最新開獎號碼", use_container_width=True) or not os.path.exists("data.txt"):
    with st.spinner("正在連線台灣彩券官方資料庫..."):
        updated = fetch_taiwan_lottery()
        if updated:
            st.success(f"更新成功！共載入 {len(updated)} 期真實開獎資料（最新一期：{updated[-1]}）")

history_data = load_data()
if len(history_data) < 60:
    st.warning("目前資料不足，請點擊上方按鈕抓取台彩歷史資料！")
    st.stop()

# ==========================================
# 2. 計算專業指標與頂部看板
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

missing_dict = get_missing_stats(history_data)
max_missing_digit = max(missing_dict, key=missing_dict.get)
last_draw = history_data[-1]

col1, col2, col3 = st.columns(3)
col1.metric("資料庫總期數", f"{len(history_data)} 期")
col2.metric("最新開獎號碼", last_draw)
col3.metric("最久未開極限冷號", f"數字 {max_missing_digit}", f"已連槓 {missing_dict[max_missing_digit]} 期", delta_color="inverse")

# ==========================================
# 3. 選號與回測引擎（支援自訂殺號）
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

    weights = []
    max_c = max(counts.values()) if counts else 1
    for i in range(10):
        d_str = str(i)
        if d_str in kill_digits:
            weights.append(0)  # 被殺掉的數字權重設為 0（絕對不會選出）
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
        digits = random.choices("0123456789", weights=weights, k=3)
        num_str = "".join(digits)
        int_digits = [int(d) for d in digits]
        digit_sum = sum(int_digits)
        span = max(int_digits) - min(int_digits)

        if strategy != "random":
            if not (10 <= digit_sum <= 17):
                continue
            if len(set(digits)) != 3:
                continue
            if not (3 <= span <= 7):
                continue
            if strategy == "pro_combo":
                if not any(d in related_digits for d in digits):
                    continue

        picks.add(num_str)
    return list(picks)

def check_win(picks, actual):
    e_win, c_win = 0, 0
    actual_sorted = sorted(actual)
    for p in picks:
        if p == actual:
            e_win += 1
        elif sorted(p) == actual_sorted:
            c_win += 1
    return e_win, c_win

# 快取回測結果，讓網頁操作更流暢
@st.cache_data(ttl=600)
def run_backtest(data):
    strategies = {
        "random":    "🎲 純隨機對照組",
        "hot":       "🔥 熱門追隨 + 跨度過濾",
        "cold":      "❄️ 冷門反彈 + 跨度過濾",
        "pro_combo": "💎 高手綜合派 (跨度+重碼鄰號+遺漏)"
    }
    scores = {k: {"exact": 0, "combo": 0, "weighted_score": 0} for k in strategies}
    window_size = 50
    total_len = len(data)

    for i in range(window_size, total_len):
        past_50 = data[i - window_size : i]
        actual = data[i]
        multiplier = 2 if (i >= total_len - 30) else 1
        for key in strategies:
            e, c = check_win(generate_picks(past_50, key, 5), actual)
            scores[key]["exact"] += e
            scores[key]["combo"] += c
            scores[key]["weighted_score"] += (e * 5 + c * 1) * multiplier

    best_k = max(strategies.keys(), key=lambda k: scores[k]["weighted_score"])
    return strategies, scores, best_k, total_len - window_size

strategies, scores, best_strategy, test_periods = run_backtest(history_data)

# ==========================================
# 4. 殺號設定與最新推薦號碼區塊
# ==========================================
st.divider()
st.subheader("✂️ 步驟一：自訂殺號（可選，排除不想買的數字）")
kill_list = st.multiselect(
    "勾選你認為下一期「絕對不會開出」的數字（最多建議殺 3 個，避免無牌可選）：",
    options=[str(i) for i in range(10)],
    default=[]
)

st.subheader("✨ 步驟二：AI 推薦號碼（建議買 6 組彩）")
st.info(f"🤖 **自動修正引擎判定**：綜合歷史與近 30 期風向，本輪採用 **【{strategies[best_strategy]}】**")

if "current_picks" not in st.session_state or st.button("🎲 重新演算 5 組推薦號碼", type="primary", use_container_width=True):
    st.session_state.current_picks = generate_picks(history_data[-50:], best_strategy, 5, kill_list)

picks_to_show = st.session_state.current_picks

if not picks_to_show:
    st.error("⚠️ 殺號條件太嚴格，找不到符合跨度與和值的組合！請減少殺號數量後再按一次重新演算。")
else:
    cols = st.columns(5)
    for idx, num in enumerate(picks_to_show):
        ints = [int(d) for d in num]
        with cols[idx]:
            st.metric(label=f"第 {idx+1} 組", value=num, delta=f"和{sum(ints)} / 跨{max(ints)-min(ints)}", delta_color="off")

    if st.button("📌 儲存這 5 組號碼到「我的對獎紀錄本」", use_container_width=True):
        save_record(last_draw, picks_to_show)
        st.toast("✅ 已成功存入對獎紀錄本！")

# ==========================================
# 5. 我的自動對獎紀錄本
# ==========================================
st.divider()
st.subheader("📒 我的自動對獎紀錄本")
saved_records = load_records()

if not saved_records:
    st.caption("目前還沒有儲存任何預測紀錄。產生號碼後點擊上方「📌 儲存」按鈕，開獎後系統會自動幫你對獎！")
else:
    for rec in saved_records:
        # 找出這筆紀錄儲存之後，台彩最新開出的號碼進行自動比對
        after_draw = rec["after_draw"]
        my_nums = rec["picks"]
        
        # 比對最新一期開獎號碼 (last_draw)
        status_text = f"⏳ 等待下一期開獎（依據 {after_draw} 期後預測）"
        if after_draw != last_draw:
            e, c = check_win(my_nums, last_draw)
            if e > 0:
                status_text = f"🎉 **恭喜中正彩！**（對照開獎 `{last_draw}`）"
            elif c > 0:
                status_text = f"🎊 **恭喜中組彩！**（對照開獎 `{last_draw}`）"
            else:
                status_text = f"💨 未中獎（開出 `{last_draw}`）"
                
        st.markdown(f"**{rec['time']}** ｜ 號碼：`{' 、 '.join(my_nums)}` ｜ {status_text}")

# ==========================================
# 6. 歷史回測與遺漏圖表
# ==========================================
st.divider()
st.subheader(f"🏆 過去 {test_periods} 期四大策略實戰成績單")
report_data = []
for k, name in strategies.items():
    e, c = scores[k]["exact"], scores[k]["combo"]
    rate = ((e + c) / test_periods) * 100
    report_data.append({"策略名稱": name, "正彩": f"{e} 次", "組彩": f"{c} 次", "總命中率": f"{rate:.2f}%"})
st.table(report_data)

st.subheader("📊 0~9 數字「當前遺漏期數」監控圖")
st.bar_chart({f"號碼 {i}": missing_dict[str(i)] for i in range(10)})
