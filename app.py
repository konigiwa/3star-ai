import streamlit as st
import requests
import urllib3
import os
import random
from datetime import datetime, timedelta, timezone
from collections import Counter

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
st.set_page_config(page_title="3星彩 AI 黃金鐵三角戰情室", page_icon="🎯", layout="centered")

SHEET_ID = "1RUXRF7IF662hDFdUglYi6VllRt1luzeU15BtBGy0YuU"
BASE_GS_URL = "https://" + "docs.google" + ".com/spreadsheets/d/" + SHEET_ID
GAS_WEBAPP_URL = "https://script.google.com/macros/s/AKfycbz078lN7upEwoWBZgg5bhYRZ2_80ClzTuOSnPjHdPyzmyH5rLtvVmW3OTS-rQvv5NIn/exec"

# ==========================================
# 1. 雲端免金鑰直連讀寫引擎
# ==========================================
@st.cache_data(ttl=15)
def load_sheet_snapshot():
    try:
        r = requests.get(BASE_GS_URL + "/gviz/tq?tqx=out:csv&gid=0", timeout=10)
        r.encoding = "utf-8"
        if r.status_code != 200:
            return [], ""
        lines = [line for line in r.text.splitlines() if line.strip()]
        if not lines:
            return [], ""
        header = [p.strip().strip('"') for p in lines[0].split(",")]
        auto_until = header[5].strip() if len(header) >= 6 else ""
        records = []
        for line in lines[1:]:
            row = [p.strip().strip('"') for p in line.split(",")]
            if len(row) >= 4:
                records.append({"time": row[0], "after_draw": row[1], "mode": row[2], "picks": row[3]})
            elif len(row) == 3:
                records.append({"time": row[0], "after_draw": row[1], "mode": "🛡️ 第1名：馬可夫鎖尾派", "picks": row[2]})
        return list(reversed(records)), auto_until
    except Exception:
        return [], ""

@st.cache_data(ttl=15)
def load_cloud_history():
    try:
        r = requests.get(BASE_GS_URL + "/gviz/tq?tqx=out:csv&sheet=history", timeout=10)
        r.encoding = "utf-8"
        if r.status_code != 200:
            return {}, f"連線異常 ({r.status_code})"
        res = {}
        for line in r.text.splitlines()[1:]:
            parts = [p.strip().strip('"') for p in line.split(",")]
            if len(parts) >= 2:
                p_str, n_str = parts[0].strip(), parts[1].strip().zfill(3)
                if p_str and len(n_str) == 3 and n_str.isdigit():
                    res[p_str] = n_str
        return res, f"雲端已同步 ({len(res)} 筆新開獎)"
    except Exception as e:
        return {}, f"讀取錯誤：{e}"

def call_gas_write(payload):
    try:
        import json
        payload["token"] = "my3star888"
        r = requests.get(GAS_WEBAPP_URL, params={"payload": json.dumps(payload)}, timeout=15)
        if r.status_code == 200 and "OK" in r.text:
            load_sheet_snapshot.clear()
            return True
        st.error(f"雲端寫入異常（狀態碼 {r.status_code}：{r.text[:60]}）")
    except Exception as e:
        st.error(f"寫入連線失敗：{e}")
    return False


def save_records_batch(rows_list):
    return call_gas_write({"action": "append_rows", "rows": rows_list}) if rows_list else False

def save_record(target_after_draw, mode_label, picks):
    now_str = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")
    return save_records_batch([[now_str, str(target_after_draw), mode_label, " 、 ".join(picks)]])

def clear_records():
    return call_gas_write({"action": "clear"})

def set_auto_until(date_str):
    return call_gas_write({"action": "set_auto", "date_str": date_str})
# ==========================================
# 2. 頂部精簡戰情室（標題 + 同步 + 3大指標 + 紅綠燈）
# ==========================================
records_map = {}
if os.path.exists("data.txt"):
    with open("data.txt", "r", encoding="utf-8") as f:
        for line in f:
            if ":" in line:
                p, n = line.strip().split(":", 1)
                p, n = p.strip(), n.strip().zfill(3)
                if len(n) == 3 and n.isdigit():
                    records_map[p] = n

cloud_hist, sync_status = load_cloud_history()
records_map.update(cloud_hist)
sorted_p = sorted(records_map.keys(), key=lambda x: (0, int(x)) if x.isdigit() else (1, x))
history_data = [records_map[p] for p in sorted_p]

head_col1, head_col2 = st.columns([3, 1])
with head_col1:
    st.title("🎯 3星彩 AI 戰情室")
    st.caption(f"📡 {sync_status} ｜ 黃金鐵三角演算法")
with head_col2:
    st.write("")
    if st.button("🔄 同步開獎", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

if len(history_data) < 60:
    st.warning("資料不足 60 期，請檢查 data.txt 或試算表 history 分頁。")
    st.stop()

def get_missing_stats(data):
    return {str(d): next((i for i, num in enumerate(reversed(data)) if str(d) in num), len(data)) for d in range(10)}

def get_tail_missing(data):
    return {str(d): next((i for i, num in enumerate(reversed(data)) if num[2] == str(d)), len(data)) for d in range(10)}

def check_entry_signal(data):
    tail_miss = get_tail_missing(data)
    max_tail_m = max(tail_miss.values())
    recent_sums = [sum(int(c) for c in num) for num in data[-3:]]
    extreme_sum = all(s <= 10 for s in recent_sums) or all(s >= 17 for s in recent_sums)
    if max_tail_m >= 16 or extreme_sum:
        reasons = []
        if max_tail_m >= 16: reasons.append(f"尾數極限遺漏 {max_tail_m} 期")
        if extreme_sum: reasons.append(f"連3期和值偏態 {recent_sums}")
        return True, " ＋ ".join(reasons)
    return False, f"尾數最大遺漏 {max_tail_m} 期（正常波動）"

tail_missing_dict = get_tail_missing(history_data)
max_tail_digit = max(tail_missing_dict, key=tail_missing_dict.get)
last_draw = history_data[-1]
is_green_light, signal_reason = check_entry_signal(history_data)

c1, c2, c3 = st.columns(3)
c1.metric("大數據總期數", f"{len(history_data)} 期")
c2.metric("最新開獎號碼", last_draw)
c3.metric("最冷個位數", f"尾數 {max_tail_digit}", f"連槓 {tail_missing_dict[max_tail_digit]} 期", delta_color="inverse")

if is_green_light:
    st.success(f"🟢 **進場訊號：亮綠燈（建議出手）** ｜ {signal_reason}")
else:
    st.info(f"🟡 **進場訊號：亮黃燈（建議觀望）** ｜ {signal_reason}")
# ==========================================
# 3. 黃金鐵三角演算法與回測引擎
# ==========================================
def generate_picks(past_data, strategy, count=5, kill_digits=None):
    kill_digits = set(kill_digits or [])
    allowed = [str(i) for i in range(10) if str(i) not in kill_digits]
    if len(allowed) < 3:
        return []

    counts = Counter("".join(past_data))
    missing = get_missing_stats(past_data)
    tail_miss = get_tail_missing(past_data)
    prev_num = past_data[-1]
    related_digits = {str((int(ch) + delta) % 10) for ch in prev_num for delta in (-1, 0, 1)}

    if strategy == "low_risk_tail":
        last_tail = prev_num[2]
        trans = Counter(
            past_data[i + 1][2]
            for i in range(len(past_data) - 1)
            if past_data[i][2] == last_tail
        )
        total_trans = max(1, sum(trans.values()))
        scored_tails = []
        for d in allowed:
            m_prob = trans.get(d, 0) / total_trans
            miss_bonus = min(tail_miss.get(d, 0), 20) / 20.0
            score = m_prob * 0.65 + miss_bonus * 0.35
            scored_tails.append((score, d))
        scored_tails.sort(reverse=True)

        picks = []
        for _, t_d in scored_tails[:count]:
            c_hun = Counter(num[0] for num in past_data if num[2] == t_d and num[0] in allowed)
            c_ten = Counter(num[1] for num in past_data if num[2] == t_d and num[1] in allowed)
            hun = c_hun.most_common(1)[0][0] if c_hun else allowed[0]
            ten = c_ten.most_common(1)[0][0] if c_ten else allowed[-1]
            cand = f"{hun}{ten}{t_d}"
            if cand not in picks:
                picks.append(cand)
        return picks[:count]

    if strategy == "wheel_4":
        scored_4 = []
        for d in allowed:
            s = missing.get(d, 0) * 1.3 + counts.get(d, 0) * 0.4 + (2.5 if d in related_digits else 0)
            scored_4.append((s, d))
        scored_4.sort(reverse=True)
        top_pool = [d for _, d in scored_4[:min(5, len(scored_4))]]
        combos = []
        for i in range(len(top_pool)):
            for j in range(i + 1, len(top_pool)):
                for k in range(j + 1, len(top_pool)):
                    combos.append(f"{top_pool[i]}{top_pool[j]}{top_pool[k]}")
        return combos[:count]

    # pro_combo 與其他策略：候選打分排序
    candidates = []
    for d1 in allowed:
        for d2 in allowed:
            for d3 in allowed:
                if d1 == d2 or d2 == d3 or d1 == d3:
                    continue
                nums = [int(d1), int(d2), int(d3)]
                s_val = sum(nums)
                span = max(nums) - min(nums)
                odd_cnt = sum(1 for x in nums if x % 2 == 1)
                big_cnt = sum(1 for x in nums if x >= 5)

                base = sum(missing.get(c, 0) * 0.8 + counts.get(c, 0) * 0.3 for c in (d1, d2, d3))
                if strategy == "pro_combo":
                    score = base
                    if 10 <= s_val <= 17:
                        score += 3.0
                    if 3 <= span <= 7:
                        score += 2.0
                    if odd_cnt in (1, 2):
                        score += 1.5
                    if big_cnt in (1, 2):
                        score += 1.5
                    if any(c in related_digits for c in (d1, d2, d3)):
                        score += 2.0
                elif strategy == "random":
                    score = 0.0
                else:
                    score = base
                candidates.append((score, f"{d1}{d2}{d3}"))

    if strategy == "random":
        rng = random.Random(len(past_data) + sum(int(x) for x in prev_num))
        pool = [c for _, c in candidates]
        rng.shuffle(pool)
        return pool[:count]

    candidates.sort(key=lambda x: x[0], reverse=True)
    return [c for _, c in candidates[:count]]

    weights = [0 if str(i) in kill_digits else ((missing[str(i)] * 1.5) + counts.get(str(i), 0) + 1 if strategy == "pro_combo" else 1) for i in range(10)]
    if sum(weights) == 0: return []

    picks, attempts = set(), 0
    while len(picks) < count and attempts < 300:
        attempts += 1
        digits = random.choices("0123456789", weights=weights, k=3)
        int_d = [int(d) for d in digits]
        if strategy != "random":
            if not (10 <= sum(int_d) <= 17) or len(set(digits)) != 3 or not (3 <= max(int_d) - min(int_d) <= 7):
                continue
            if strategy == "pro_combo":
                if sum(1 for x in int_d if x % 2 == 1) not in (1, 2) or sum(1 for x in int_d if x >= 5) not in (1, 2):
                    continue
                if not any(d in related_digits for d in digits):
                    continue
        picks.add("".join(digits))
    return list(picks)

def evaluate_ticket(pred, actual):
    if pred == actual: return 5000, "壹獎 $5,000"
    if pred[1:] == actual[1:]: return 500, "貳獎 $500"
    if pred[2] == actual[2]: return 50, "參獎 $50"
    return 0, ""

@st.cache_data(ttl=600)
def run_backtest(data):
    strategies = {
        "low_risk_tail": "🛡️ 第1名：馬可夫鏈鎖尾派（2注 $50）",
        "pro_combo":     "🧬 第2名：國際奇偶＋大小＋和值綜合濾網（5注 $125）",
        "wheel_4":       "🚦 第3名：紅綠燈＋4碼縮水輪盤派（綠燈5注）",
        "random":        "🎲 純隨機選號對照組（5注 $125）"
    }
    scores = {k: {"wins": 0, "plays": 0, "cost": 0, "prize": 0} for k in strategies}
    for i in range(50, len(data)):
        past_50, actual = data[i - 50 : i], data[i]
        green_ok, _ = check_entry_signal(past_50)
        for key in strategies:
            if key == "wheel_4" and not green_ok: continue
            picks = generate_picks(past_50, key, 5)
            scores[key]["plays"] += 1
            scores[key]["cost"] += len(picks) * 25
            prize = sum(evaluate_ticket(p, actual)[0] for p in picks)
            if prize > 0:
                scores[key]["wins"] += 1
                scores[key]["prize"] += prize
    return strategies, scores, len(data) - 50

strategies, scores, test_periods = run_backtest(history_data)
# ==========================================
# 4. 三大清爽功能分頁（Tabs）
# ==========================================
tab1, tab2, tab3 = st.tabs(["🎯 本期黃金鐵三角選號", "📒 雲端對獎與自動託管", "📊 歷史回測與數據圖"])

# --- 分頁 1：本期黃金鐵三角選號 ---
with tab1:
    with st.expander("✂️ 自訂殺號過濾器（點擊展開，預設不殺號）"):
        kill_list = st.multiselect("勾選排除不想買的數字（最多建議 3 個）：", [str(i) for i in range(10)], default=[])
        if st.button("🎲 套用殺號並重新演算"):
            st.session_state.pop("tri_picks", None)

    if "tri_picks" not in st.session_state or st.session_state.get("tri_draw") != last_draw:
        st.session_state.tri_picks = {
            "m1": generate_picks(history_data[-50:], "low_risk_tail", 2, kill_list),
            "m2": generate_picks(history_data[-50:], "pro_combo", 5, kill_list),
            "m3": generate_picks(history_data[-50:], "wheel_4", 5, kill_list),
        }
        st.session_state.tri_draw = last_draw

    tp = st.session_state.tri_picks
    with st.container(border=True):
        st.markdown("#### 🛡️ 第 1 名：馬可夫鏈鎖尾派（2 注 \$50 • 最穩守備）")
        st.write(" 、 ".join([f"**`{x}`**" for x in tp["m1"]]) or "無符合號碼")
        if st.button("📌 儲存第 1 名注單至對獎本", key="btn_m1", use_container_width=True):
            if save_record(last_draw, "🛡️ 第1名：馬可夫鎖尾派", tp["m1"]):
                st.success("✅ 已存入對獎本！"); st.rerun()

    with st.container(border=True):
        st.markdown("#### 🧬 第 2 名：國際奇偶＋大小＋和值濾網（5 注 \$125 • 主力進攻）")
        st.write(" 、 ".join([f"**`{x}`**" for x in tp["m2"]]) or "無符合號碼")
        if st.button("📌 儲存第 2 名注單至對獎本", key="btn_m2", use_container_width=True):
            if save_record(last_draw, "🧬 第2名：國際奇偶大小濾網", tp["m2"]):
                st.success("✅ 已存入對獎本！"); st.rerun()

    with st.container(border=True):
        st.markdown("#### 🚦 第 3 名：紅綠燈＋4碼縮水輪盤（5 注 \$125 • 偏態狙擊）")
        st.write(" 、 ".join([f"**`{x}`**" for x in tp["m3"]]) or "無符合號碼")
        if st.button("📌 儲存第 3 名注單至對獎本", key="btn_m3", use_container_width=True):
            if save_record(last_draw, "🚦 第3名：紅綠燈4碼輪盤", tp["m3"]):
                st.success("✅ 已存入對獎本！"); st.rerun()

# --- 分頁 2：雲端對獎與自動託管 ---
with tab2:
    tw_now = datetime.now(timezone(timedelta(hours=8)))
    today_str = tw_now.strftime("%Y-%m-%d")
    saved_records, auto_until_str = load_sheet_snapshot()

    with st.expander("🤖 全自動多期託管設定（展開設定自動追號天數）", expanded=not bool(auto_until_str and auto_until_str >= today_str)):
        if auto_until_str and auto_until_str >= today_str:
            st.success(f"🟢 全自動託管運行中，將持續自動追蹤至 **`{auto_until_str}`**")
        c_a1, c_a2 = st.columns([3, 1])
        with c_a1:
            auto_days = st.slider("自動追號天數：", 1, 30, 7)
        with c_a2:
            st.write("")
            if st.button("🚀 啟動託管", type="primary", use_container_width=True):
                if set_auto_until((tw_now + timedelta(days=auto_days)).strftime("%Y-%m-%d")):
                    st.rerun()

    if auto_until_str and auto_until_str >= today_str and len(history_data) >= 55:
        existing = {(str(r.get("after_draw", "")).zfill(3), str(r.get("mode", "")).strip()) for r in saved_records}
        batch = []
        now_s = tw_now.strftime("%Y-%m-%d %H:%M")
        for off in range(2, -1, -1):
            idx = len(history_data) - 1 - off
            if idx < 50: continue
            dc, sl = history_data[idx], history_data[idx - 50 : idx + 1]
            for mc, ml in [("low_risk_tail", "🛡️ 第1名：馬可夫鎖尾派"), ("pro_combo", "🧬 第2名：國際奇偶大小濾網")]:
                if (dc, ml) not in existing:
                    ap = generate_picks(sl, mc, 5, [])
                    if ap:
                        batch.append([now_s, str(dc), ml, " 、 ".join(ap)])
                        existing.add((dc, ml))
        if batch and save_records_batch(batch):
            st.toast(f"🤖 已自動補齊 {len(batch)} 筆雙冠王預測紀錄！")
            saved_records, _ = load_sheet_snapshot()

    st.subheader("📒 未來期數實戰驗證追蹤本")
    if not saved_records:
        st.caption("目前尚無紀錄，可至第一分頁儲存或啟動自動託管。")
    else:
        draw_next = {history_data[i]: history_data[i + 1] for i in range(len(history_data) - 1)}
        grouped, order = {}, []
        for rec in saved_records:
            ad = str(rec.get("after_draw", "")).zfill(3)
            if ad not in grouped: grouped[ad] = []; order.append(ad)
            grouped[ad].append(rec)

        for ad in order[:15]:
            act = draw_next.get(ad, "")
            recs = grouped[ad]
            tot_prize = sum(evaluate_ticket(p, act)[0] for r in recs for p in [n.strip().zfill(3) for n in str(r.get("picks", "")).split("、") if n.strip()]) if act else 0
            title = f"⏳ 依據 {ad} 期後預測（等待開獎）" if not act else (f"🎉 開獎 {act} ｜ 中獎 ${tot_prize:,} 元！" if tot_prize > 0 else f"⚪ 開獎 {act} ｜ 未中獎（點擊展開對照）")
            with st.expander(title, expanded=(tot_prize > 0)):
                for r in recs:
                    nums = [n.strip().zfill(3) for n in str(r.get("picks", "")).split("、") if n.strip()]
                    badges = []
                    for p in nums:
                        if not act:
                            badges.append(f"`{p}`")
                        else:
                            pr, desc = evaluate_ticket(p, act)
                            if pr > 0: badges.append(f"<span style='background:#FF4B4B;color:white;padding:2px 6px;border-radius:4px;'>🎯 {p} ({desc})</span>")
                            elif any(p[k] == act[k] for k in range(3)): badges.append(f"<span style='background:#FFEBEB;color:#B80000;border:1px solid #FF4B4B;padding:2px 6px;border-radius:4px;'>{p}</span>")
                            else: badges.append(f"`{p}`")
                    st.markdown(f"**{r.get('mode')}**：" + " ".join(badges), unsafe_allow_html=True)

        with st.expander("🗑️ 清空雲端對獎紀錄"):
            if st.checkbox("確認永久清空所有雲端紀錄") and st.button("🚨 立即清空"):
                if clear_records(): st.rerun()

# --- 分頁 3：歷史回測與數據圖 ---
with tab3:
    st.subheader(f"🏆 過去 {test_periods} 期大數據回測排行榜")
    st.table([{
        "演算法策略": name,
        "出手期數": f"{scores[k]['plays']} 期",
        "有獎命中率": f"{(scores[k]['wins']/max(1,scores[k]['plays']))*100:.1f}%",
        "總成本": f"${scores[k]['cost']:,}",
        "總獎金": f"${scores[k]['prize']:,}",
        "資金回收率": f"{(scores[k]['prize']/max(1,scores[k]['cost']))*100:.1f}%"
    } for k, name in strategies.items()])

    st.subheader("📊 0~9 個位數（尾數）當前連槓遺漏圖")
    st.bar_chart({f"尾數 {i}": tail_missing_dict[str(i)] for i in range(10)})
