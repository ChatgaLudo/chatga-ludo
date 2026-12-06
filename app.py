import os, threading, sqlite3, time, random, string, json
from flask import Flask, render_template, request, jsonify
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo, MenuButtonWebApp

BOT_TOKEN = "9069503151:AAH7l3BHW5ghxCeq5xwo1jh0OLuOhtS3uqU"
ADMIN_ID = 7086003511
GAME_URL = "https://chatga-ludo.onrender.com"
DB_PATH = "chatgaludo.db"

bot = telebot.TeleBot(BOT_TOKEN)
app = Flask(__name__)

conn = sqlite3.connect(DB_PATH, check_same_thread=False)
c = conn.cursor()

c.execute('''CREATE TABLE IF NOT EXISTS players (
    player_id TEXT PRIMARY KEY,
    name TEXT,
    phone TEXT UNIQUE,
    pin TEXT,
    coins INTEGER DEFAULT 10,
    wins INTEGER DEFAULT 0
)''')

c.execute('''CREATE TABLE IF NOT EXISTS coin_orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    player_id TEXT,
    method TEXT,
    coins INTEGER,
    amount INTEGER,
    trx_id TEXT UNIQUE,
    status TEXT DEFAULT 'Pending',
    created_at TEXT
)''')

c.execute('''CREATE TABLE IF NOT EXISTS game_rooms (
    room_code TEXT PRIMARY KEY,
    game_type TEXT DEFAULT 'ludo',
    host_id TEXT,
    players_json TEXT,
    state_json TEXT,
    entry_fee INTEGER DEFAULT 2,
    status TEXT DEFAULT 'waiting',
    updated_at INTEGER
)''')

c.execute('CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, val TEXT)')
conn.commit()

def get_setting(k, d):
    c.execute("SELECT val FROM settings WHERE key = ?", (k,))
    r = c.fetchone()
    return r[0] if r else d

def set_setting(k, v):
    c.execute("INSERT OR REPLACE INTO settings (key, val) VALUES (?, ?)", (k, v))
    conn.commit()

def gen_pid():
    while True:
        pid = "CL" + "".join(random.choices(string.digits, k=5))
        c.execute("SELECT player_id FROM players WHERE player_id = ?", (pid,))
        if not c.fetchone():
            return pid
@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/auth', methods=['POST'])
def api_auth():
    d = request.json
    mode = d.get("mode")
    phone = d.get("phone", "").strip()
    pin = d.get("pin", "").strip()
    name = d.get("name", "Raozan Star").strip()

    if len(phone) < 11 or len(pin) < 4:
        return jsonify({"ok": False, "msg": "সঠিক ১১ ডিজিটের মোবাইল নম্বর ও ৪ সংখ্যার PIN দিন!"})

    c.execute("SELECT player_id, pin FROM players WHERE phone = ?", (phone,))
    row = c.fetchone()

    if mode == "register":
        if row:
            return jsonify({"ok": False, "msg": "এই নম্বরে আগেই অ্যাকাউন্ট খোলা আছে! লগইন করুন।"})
        pid = gen_pid()
        free_coins = int(get_setting("welcome_coins", "10"))
        c.execute("INSERT INTO players (player_id, name, phone, pin, coins, wins) VALUES (?, ?, ?, ?, ?, 0)", (pid, name, phone, pin, free_coins))
        conn.commit()
        try:
            bot.send_message(ADMIN_ID, f"👑 **নতুন CHATGA LUDO প্লেয়ার!**\n• নাম: **{name}**\n• ফোন: `{phone}`\n• ID: `{pid}` (বোনাস: {free_coins} Coins)", parse_mode="Markdown")
        except Exception:
            pass
        return jsonify({"ok": True, "player_id": pid})
    else:
        if not row or row[1] != pin:
            return jsonify({"ok": False, "msg": "ভুল মোবাইল নম্বর বা PIN!"})
        return jsonify({"ok": True, "player_id": row[0]})

@app.route('/api/profile/<pid>')
def api_profile(pid):
    c.execute("SELECT player_id, name, phone, coins, wins FROM players WHERE player_id = ?", (pid,))
    r = c.fetchone()
    if not r:
        return jsonify({"ok": False})
    entry_fee = int(get_setting("online_fee", "2"))
    return jsonify({
        "ok": True,
        "player": {"id": r[0], "name": r[1], "phone": r[2], "coins": r[3], "wins": r[4]},
        "online_fee": entry_fee
    })

@app.route('/api/buy_coins', methods=['POST'])
def api_buy_coins():
    d = request.json
    pid = d.get("player_id")
    method = d.get("method")
    coins = int(d.get("coins", 0))
    trx_id = d.get("trx_id", "").strip().upper()
    amount = coins * 2

    if coins < 5 or len(trx_id) < 5:
        return jsonify({"ok": False, "msg": "সর্বনিম্ন ৫ কয়েন (১০ টাকা) এবং সঠিক TrxID দিন!"})

    c.execute("SELECT id FROM coin_orders WHERE trx_id = ?", (trx_id,))
    if c.fetchone():
        return jsonify({"ok": False, "msg": "এই TrxID ইতিপূর্বে ব্যবহার করা হয়েছে!"})

    now_s = time.strftime("%d %b %I:%M %p")
    c.execute("INSERT INTO coin_orders (player_id, method, coins, amount, trx_id, status, created_at) VALUES (?, ?, ?, ?, ?, 'Pending', ?)", (pid, method, coins, amount, trx_id, now_s))
    oid = c.lastrowid
    conn.commit()

    mk = InlineKeyboardMarkup()
    mk.add(
        InlineKeyboardButton(f"✅ Approve ({coins} Coins)", callback_data=f"cl_ok_{oid}"),
        InlineKeyboardButton("❌ Reject", callback_data=f"cl_no_{oid}")
    )
    msg = (
        f"👑 **CHATGA LUDO - Coin Order!**\n"
        f"• Player ID: `{pid}`\n"
        f"• মাধ্যম: **{method}**\n"
        f"• কয়েন: **{coins} Coins** (মোট: **{amount} টাকা**)\n"
        f"• TrxID: `{trx_id}`"
    )
    try:
        bot.send_message(ADMIN_ID, msg, parse_mode="Markdown", reply_markup=mk)
    except Exception:
        pass
    return jsonify({"ok": True, "msg": f"কয়েন অর্ডার পাঠানো হয়েছে! অ্যাডমিন ভেরিফাই করলে {coins} কয়েন যোগ হবে।"})
@app.route('/api/room', methods=['POST'])
def api_room():
    d = request.json
    action = d.get("action")
    pid = d.get("player_id")
    pname = d.get("player_name", "Player")
    gtype = d.get("game_type", "ludo")
    fee = int(get_setting("online_fee", "2"))

    if action == "create":
        c.execute("SELECT coins FROM players WHERE player_id = ?", (pid,))
        r = c.fetchone()
        if not r or r[0] < fee:
            return jsonify({"ok": False, "msg": f"অনলাইনে খেলতে কমপক্ষে {fee} কয়েন লাগবে! Store থেকে কয়েন কিনুন।"})
        c.execute("UPDATE players SET coins = coins - ? WHERE player_id = ?", (fee, pid))
        code = "".join(random.choices(string.digits, k=4))
        plist = [{"id": pid, "name": pname, "slot": 0}]
        c.execute("INSERT OR REPLACE INTO game_rooms (room_code, game_type, host_id, players_json, state_json, entry_fee, status, updated_at) VALUES (?, ?, ?, ?, '{}', ?, 'waiting', ?)", (code, gtype, pid, json.dumps(plist), fee, int(time.time())))
        conn.commit()
        return jsonify({"ok": True, "room_code": code, "slot": 0, "players": plist})

    elif action == "join":
        code = d.get("room_code", "").strip()
        c.execute("SELECT game_type, players_json, entry_fee, status FROM game_rooms WHERE room_code = ?", (code,))
        rm = c.fetchone()
        if not rm:
            return jsonify({"ok": False, "msg": "ভুল রুম কোড! সঠিক ৪ ডিজিটের কোড দিন।"})
        rm_gtype, p_raw, rm_fee, status = rm
        plist = json.loads(p_raw)
        existing_slot = next((x["slot"] for x in plist if x["id"] == pid), None)
        if existing_slot is not None:
            return jsonify({"ok": True, "room_code": code, "game_type": rm_gtype, "slot": existing_slot, "players": plist})
        if len(plist) >= 4:
            return jsonify({"ok": False, "msg": "এই রুমটি ইতিমধ্যে ৪ জনে পূর্ণ হয়ে গেছে!"})

        c.execute("SELECT coins FROM players WHERE player_id = ?", (pid,))
        pr = c.fetchone()
        if not pr or pr[0] < rm_fee:
            return jsonify({"ok": False, "msg": f"এই রুমে জয়েন করতে {rm_fee} কয়েন প্রয়োজন!"})
        c.execute("UPDATE players SET coins = coins - ? WHERE player_id = ?", (rm_fee, pid))
        new_slot = len(plist)
        plist.append({"id": pid, "name": pname, "slot": new_slot})
        c.execute("UPDATE game_rooms SET players_json = ?, status = 'playing', updated_at = ? WHERE room_code = ?", (json.dumps(plist), int(time.time()), code))
        conn.commit()
        return jsonify({"ok": True, "room_code": code, "game_type": rm_gtype, "slot": new_slot, "players": plist})

    elif action == "push_state":
        code = d.get("room_code")
        state_str = json.dumps(d.get("state", {}))
        c.execute("UPDATE game_rooms SET state_json = ?, status = 'playing', updated_at = ? WHERE room_code = ?", (state_str, int(time.time()), code))
        conn.commit()
        return jsonify({"ok": True})

    elif action == "pull_state":
        code = d.get("room_code")
        c.execute("SELECT players_json, state_json, status FROM game_rooms WHERE room_code = ?", (code,))
        rm = c.fetchone()
        if not rm:
            return jsonify({"ok": False})
        return jsonify({"ok": True, "players": json.loads(rm[0]), "state": json.loads(rm[1]), "status": rm[2]})

    elif action == "win":
        reward = int(d.get("reward", 4))
        c.execute("UPDATE players SET wins = wins + 1, coins = coins + ? WHERE player_id = ?", (reward, pid))
        conn.commit()
        return jsonify({"ok": True})

    return jsonify({"ok": False})
@bot.message_handler(commands=['start', 'admin'])
def tg_start(m):
    mk = InlineKeyboardMarkup()
    mk.add(InlineKeyboardButton("👑 Play CHATGA LUDO & 2P Games", web_app=WebAppInfo(url=GAME_URL)))
    mk.add(InlineKeyboardButton("🤖 Download Chatga Ludo App", url=GAME_URL))

    if m.from_user.id != ADMIN_ID:
        bot.reply_to(m, "👑 **স্বাগতম CHATGA LUDO-তে!**\nরাউজান, রাঙ্গুনিয়া, খাগড়াছড়ি ও কক্সবাজার এরিনায় লুডু, সাপ-লুডু ও ২ প্লেয়ার চ্যালেঞ্জ খেলতে নিচের বাটনে চাপুন:", parse_mode="Markdown", reply_markup=mk)
        return

    fee = get_setting("online_fee", "2")
    w_coins = get_setting("welcome_coins", "10")
    msg = (
        "👑 **CHATGA LUDO অ্যাডমিন প্যানেল**\n"
        f"• অনলাইন ম্যাচ ফি: **{fee} Coins** | ওয়েলকাম বোনাস: **{w_coins} Coins**\n\n"
        "🪙 **কয়েন ও প্লেয়ার কন্ট্রোল:**\n"
        "• কয়েন যোগ: `/addcoins CL12345 20`\n"
        "• কয়েন বিয়োগ: `/cutcoins CL12345 10`\n"
        "• অনলাইন ম্যাচ ফি বদল: `/setfee 2`\n"
        "• প্লেয়ার চেক: `/player CL12345` | সব প্লেয়ার: `/players`\n"
        "• ডাটাবেস ব্যাকআপ: `/backup`"
    )
    bot.reply_to(m, msg, parse_mode="Markdown", reply_markup=mk)

@bot.message_handler(commands=['setfee'])
def tg_set_fee(m):
    if m.from_user.id != ADMIN_ID:
        return
    try:
        _, f_str = m.text.strip().split()
        set_setting("online_fee", str(int(f_str)))
        bot.reply_to(m, f"✅ অনলাইন ম্যাচ এন্ট্রি ফি **{int(f_str)} Coins** সেট করা হয়েছে!", parse_mode="Markdown")
    except Exception:
        bot.reply_to(m, "❌ নিয়ম: `/setfee 2`", parse_mode="Markdown")

@bot.message_handler(commands=['addcoins'])
def tg_add_coins(m):
    if m.from_user.id != ADMIN_ID:
        return
    try:
        _, pid, cnt_str = m.text.strip().split()
        pid, cnt = pid.upper().strip(), int(cnt_str)
        c.execute("UPDATE players SET coins = coins + ? WHERE player_id = ?", (cnt, pid))
        if c.rowcount == 0:
            bot.reply_to(m, "❌ ভুল Player ID!")
            return
        conn.commit()
        bot.reply_to(m, f"✅ `{pid}` এর অ্যাকাউন্টে **{cnt} Coins** যোগ করা হয়েছে!", parse_mode="Markdown")
    except Exception:
        bot.reply_to(m, "❌ নিয়ম: `/addcoins CL12345 20`", parse_mode="Markdown")

@bot.message_handler(commands=['cutcoins'])
def tg_cut_coins(m):
    if m.from_user.id != ADMIN_ID:
        return
    try:
        _, pid, cnt_str = m.text.strip().split()
        pid, cnt = pid.upper().strip(), abs(int(cnt_str))
        c.execute("UPDATE players SET coins = MAX(0, coins - ?) WHERE player_id = ?", (cnt, pid))
        if c.rowcount == 0:
            bot.reply_to(m, "❌ ভুল Player ID!")
            return
        conn.commit()
        bot.reply_to(m, f"➖ `{pid}` এর অ্যাকাউন্ট থেকে **{cnt} Coins** কেটে নেওয়া হয়েছে!", parse_mode="Markdown")
    except Exception:
        bot.reply_to(m, "❌ নিয়ম: `/cutcoins CL12345 10`", parse_mode="Markdown")

@bot.message_handler(commands=['player'])
def tg_player_info(m):
    if m.from_user.id != ADMIN_ID:
        return
    try:
        _, pid = m.text.strip().split()
        pid = pid.upper().strip()
        c.execute("SELECT name, phone, coins, wins FROM players WHERE player_id = ?", (pid,))
        r = c.fetchone()
        if not r:
            bot.reply_to(m, "❌ এই Player ID খুঁজে পাওয়া যায়নি!")
            return
        bot.reply_to(m, f"👑 নাম: **{r[0]}** (`{pid}`)\n📞 ফোন: `{r[1]}`\n🪙 কয়েন: **{r[2]} Coins**\n🏆 মোট জয়: **{r[3]}**", parse_mode="Markdown")
    except Exception:
        bot.reply_to(m, "❌ নিয়ম: `/player CL12345`", parse_mode="Markdown")

@bot.message_handler(commands=['players'])
def tg_all_players(m):
    if m.from_user.id != ADMIN_ID:
        return
    c.execute("SELECT player_id, name, phone, coins, wins FROM players ORDER BY wins DESC")
    rows = c.fetchall()
    msg = f"👥 **মোট প্লেয়ার: {len(rows)} জন**\n\n"
    for pid, name, phone, coins, wins in rows[:40]:
        msg += f"• `{pid}` ({name} - {phone}) ➔ 🪙 **{coins}** | 🏆 **{wins}**\n"
    bot.reply_to(m, msg, parse_mode="Markdown")

@bot.message_handler(commands=['backup'])
def tg_backup(m):
    if m.from_user.id != ADMIN_ID:
        return
    with open(DB_PATH, 'rb') as f:
        bot.send_document(ADMIN_ID, f, caption="💾 **CHATGA LUDO Database Backup!**", parse_mode="Markdown")

@bot.callback_query_handler(func=lambda call: True)
def cb_handler(call):
    if call.from_user.id != ADMIN_ID:
        return
    bot.answer_callback_query(call.id)
    parts = call.data.split("_")

    if call.data.startswith("cl_ok_"):
        oid = int(parts[-1])
        c.execute("SELECT player_id, coins, status FROM coin_orders WHERE id = ?", (oid,))
        row = c.fetchone()
        if not row or row[-1] != "Pending":
            bot.edit_message_text("⚠️ এই অর্ডারটি আগেই প্রসেস করা হয়েছে।", ADMIN_ID, call.message.message_id)
            return
        pid, coins, _ = row
        c.execute("UPDATE coin_orders SET status = 'Approved' WHERE id = ?", (oid,))
        c.execute("UPDATE players SET coins = coins + ? WHERE player_id = ?", (coins, pid))
        conn.commit()
        bot.edit_message_text(f"✅ **Approved!** `{pid}` এর অ্যাকাউন্টে **{coins} Coins** যোগ করা হয়েছে।", ADMIN_ID, call.message.message_id, parse_mode="Markdown")

    elif call.data.startswith("cl_no_"):
        oid = int(parts[-1])
        c.execute("UPDATE coin_orders SET status = 'Rejected' WHERE id = ? AND status = 'Pending'", (oid,))
        conn.commit()
        bot.edit_message_text("❌ কয়েন অর্ডার বাতিল করা হয়েছে।", ADMIN_ID, call.message.message_id)

def run_bot():
    while True:
        try:
            bot.remove_webhook()
            time.sleep(2)
            bot.set_chat_menu_button(
                menu_button=MenuButtonWebApp(
                    type="web_app",
                    text="Play CHATGA LUDO",
                    web_app=WebAppInfo(url=GAME_URL)
                )
            )
            bot.infinity_polling(timeout=20, long_polling_timeout=10, skip_pending=True)
        except Exception as e:
            print("Bot restart:", e)
            time.sleep(5)

if __name__ == "__main__":
    threading.Thread(target=run_bot, daemon=True).start()
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)
