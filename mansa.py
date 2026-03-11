import asyncio
import aiohttp
import logging
import sqlite3
import os
from datetime import datetime
from flask import Flask
from threading import Thread

from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup, BotCommand
)
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler, ContextTypes
)

# ==========================================
# ⚙️ CONFIGURATION (À REMPLIR)
# ==========================================
TOKEN = "7884533255:AAHwupfatM5q2zZ6-CmObzm2EwStrEeIioY" 
ADMIN_ID = 8050617425 # <-- Ton ID numérique Telegram

logging.basicConfig(format="%(asctime)s - %(levelname)s - %(message)s", level=logging.INFO)

# ==========================================
# 🌐 MINI-SERVEUR POUR RENDER (Keep-Alive)
# ==========================================
app_web = Flask('')

@app_web.route('/')
def home():
    return "📊 MansaCrypt Pro est opérationnel sur Render !"

def run_web():
    port = int(os.environ.get("PORT", 8080))
    app_web.run(host='0.0.0.0', port=port)

def keep_alive():
    t = Thread(target=run_web)
    t.start()

# ==========================================
# 🗄️ BASE DE DONNÉES
# ==========================================
def execute_db(query, params=()):
    conn = sqlite3.connect('bot_users.db')
    cursor = conn.cursor()
    cursor.execute(query, params)
    if query.strip().upper().startswith("SELECT"):
        res = cursor.fetchall()
        conn.close()
        return res
    conn.commit()
    conn.close()
    return []

def init_db():
    queries = [
        "CREATE TABLE IF NOT EXISTS users (user_id INTEGER PRIMARY KEY, username TEXT)",
        "CREATE TABLE IF NOT EXISTS custom_alerts (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, token_name TEXT, target_price REAL, condition TEXT)",
        "CREATE TABLE IF NOT EXISTS watchlist (user_id INTEGER, token_name TEXT, network TEXT, address TEXT, last_volume REAL DEFAULT 0, UNIQUE(user_id, token_name))"
    ]
    for q in queries: execute_db(q)

def add_user(user_id, username):
    execute_db("INSERT OR IGNORE INTO users (user_id, username) VALUES (?, ?)", (user_id, username))

# ==========================================
# 🌐 API & ANALYSE
# ==========================================
async def api_get(url):
    async with aiohttp.ClientSession() as session:
        try:
            async with session.get(url, timeout=10) as response:
                if response.status == 200: return await response.json()
        except Exception: return None
    return None

async def get_fng_index():
    data = await api_get("https://api.alternative.me/fng/")
    if data and 'data' in data:
        val = data['data'][0]
        trads = {"Extreme Fear": "Peur Extrême", "Fear": "Peur", "Neutral": "Neutre", "Greed": "Cupidité", "Extreme Greed": "Cupidité Extrême"}
        val['value_classification'] = trads.get(val['value_classification'], val['value_classification'])
        return val
    return None

async def search_crypto(query):
    data = await api_get(f"https://api.geckoterminal.com/api/v2/search/pools?query={query}")
    return data.get('data', [])[:5] if data else []

async def get_trending_tokens(network):
    data = await api_get(f"https://api.geckoterminal.com/api/v2/networks/{network}/trending_pools")
    return data.get('data', []) if data else []

async def get_new_pools(network):
    data = await api_get(f"https://api.geckoterminal.com/api/v2/networks/{network}/new_pools")
    return data.get('data', []) if data else []

async def get_crypto_news():
    data = await api_get("https://min-api.cryptocompare.com/data/v2/news/?lang=EN")
    return data.get('Data', [])[:5] if data else []

async def generate_chart_url(network, address):
    hist_data = await api_get(f"https://api.geckoterminal.com/api/v2/networks/{network}/pools/{address}/ohlcv/day?limit=10")
    if hist_data and 'data' in hist_data:
        ohlcv = hist_data['data']['attributes']['ohlcv_list']
        prices = [str(day[4]) for day in ohlcv][::-1]
        return f"https://quickchart.io/chart?c={{type:'line',data:{{labels:['','','','','','','','','',''],datasets:[{{label:'Prix',data:[{','.join(prices)}],fill:true,borderColor:'rgba(51,144,236,1)',backgroundColor:'rgba(51,144,236,0.2)'}}]}},options:{{legend:{{display:false}},scales:{{xAxes:[{{display:false}}]}}}}}}"
    return None

# ==========================================
# 📖 GUIDE & INTERFACE (Français)
# ==========================================
def get_user_guide():
    return "📖 <b>GUIDE MANSA-CRYPT PRO</b>\n\n" \
           "🔍 <b>ANALYSER :</b> <code>/analyser nom</code>\n" \
           "🛡️ <b>AUDITER :</b> <code>/audit bsc adresse</code>\n" \
           "👀 <b>SUIVRE :</b> <code>/suivre nom</code>\n" \
           "🔔 <b>ALERTE :</b> <code>/alerte nom prix</code>"

def get_main_menu_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📈 Top Tendances", callback_data='sel_trend'), InlineKeyboardButton("📋 Ma Watchlist", callback_data='btn_watchlist')],
        [InlineKeyboardButton("🌱 Nouvelles Paires", callback_data='sel_new'), InlineKeyboardButton("🚀 Gagnants / Perdants", callback_data='btn_gainers')],
        [InlineKeyboardButton("🧭 Peur & Cupidité", callback_data='btn_fng'), InlineKeyboardButton("📰 Actus", callback_data='btn_news')],
        [InlineKeyboardButton("🔍 Manuel Utilisateur", callback_data='btn_help')]
    ])

def get_net_kb(prefix):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🟣 SOLANA", callback_data=f'{prefix}_solana'), InlineKeyboardButton("🟡 BNB CHAIN", callback_data=f'{prefix}_bsc')],
        [InlineKeyboardButton("🔷 ETHEREUM", callback_data=f'{prefix}_eth'), InlineKeyboardButton("🔵 BASE", callback_data=f'{prefix}_base')],
        [InlineKeyboardButton("🔙 Retour Menu", callback_data='btn_menu')]
    ])

# ==========================================
# 🤖 HANDLERS PRINCIPAUX
# ==========================================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    add_user(update.effective_user.id, update.effective_user.username)
    await update.message.reply_text("📊 <b>MansaCrypt Pro Radar</b>\nTerminal d'analyse institutionnel.", reply_markup=get_main_menu_keyboard(), parse_mode='HTML')

async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    choix = query.data
    uid = update.effective_user.id
    kb_retour = InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Retour Menu", callback_data='btn_menu')]])

    if choix == 'btn_menu':
        await query.answer()
        await query.edit_message_text("📊 <b>MansaCrypt Pro Radar</b>", reply_markup=get_main_menu_keyboard(), parse_mode='HTML')

    elif choix == 'sel_trend':
        await query.answer()
        await query.edit_message_text("⛓️ <b>Choisis un réseau (Tendances) :</b>", reply_markup=get_net_kb('trend'), parse_mode='HTML')

    elif choix == 'sel_new':
        await query.answer()
        await query.edit_message_text("⛓️ <b>Choisis un réseau (Nouveautés) :</b>", reply_markup=get_net_kb('new'), parse_mode='HTML')

    elif choix.startswith('trend_'):
        await query.answer()
        net = choix.split('_')[1]
        data = await get_trending_tokens(net)
        text = f"🔥 <b>TENDANCES ({net.upper()})</b>\n\n"
        kb = []
        for p in data[:5]:
            name = p['attributes']['name'].split('/')[0]
            text += f"• <b>{name}</b>\n"
            kb.append(InlineKeyboardButton(f"🔍 {name[:10]}", callback_data=f"do_analyze_{name}"))
        f_kb = [kb[i:i+2] for i in range(0, len(kb), 2)]
        f_kb.append([InlineKeyboardButton("🔙 Changer réseau", callback_data='sel_trend')])
        await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(f_kb), parse_mode='HTML')

    elif choix.startswith('new_'):
        await query.answer()
        net = choix.split('_')[1]
        data = await get_new_pools(net)
        text = f"🌱 <b>NOUVEAUTÉS ({net.upper()})</b>\n\n"
        kb = []
        for p in data[:5]:
            name = p['attributes']['name'].split('/')[0]
            text += f"🆕 <b>{name}</b> | Liq: ${float(p['attributes'].get('reserve_in_usd',0)):,.0f}\n"
            kb.append(InlineKeyboardButton(f"🔍 {name[:10]}", callback_data=f"do_analyze_{name}"))
        f_kb = [kb[i:i+2] for i in range(0, len(kb), 2)]
        f_kb.append([InlineKeyboardButton("🔙 Changer réseau", callback_data='sel_new')])
        await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(f_kb), parse_mode='HTML')

    elif choix == 'btn_fng':
        await query.answer()
        f = await get_fng_index()
        if f:
            v = int(f['value'])
            e = "😨" if v < 40 else "😌" if v < 60 else "🤑"
            await query.edit_message_text(f"🧭 <b>INDICE PEUR & CUPIDITÉ</b>\n\nScore : <b>{v}/100</b> {e}\nStatut : {f['value_classification']}", reply_markup=kb_retour, parse_mode='HTML')

    elif choix == 'btn_help':
        await query.answer()
        await query.edit_message_text(get_user_guide(), reply_markup=kb_retour, parse_mode='HTML')

    elif choix.startswith("do_analyze_"):
        await query.answer()
        t_name = choix.split('_', 2)[2]
        pools = await search_crypto(t_name)
        if not pools: return
        p = pools[0]
        attr = p['attributes']
        text = f"📊 <b>ANALYSE : {t_name}</b>\n\n💵 Prix : ${round(float(attr.get('base_token_price_usd',0)),6)}"
        chart = await generate_chart_url(p['relationships']['network']['data']['id'], attr['address'])
        await query.message.delete()
        if chart: await context.bot.send_photo(chat_id=query.message.chat_id, photo=chart, caption=text, reply_markup=kb_retour, parse_mode='HTML')
        else: await context.bot.send_message(chat_id=query.message.chat_id, text=text, reply_markup=kb_retour, parse_mode='HTML')

# ==========================================
# 👑 ADMIN & COMMANDES TEXTE
# ==========================================
async def broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID: return
    msg = " ".join(context.args)
    users = execute_db("SELECT user_id FROM users")
    for u in users:
        try: await context.bot.send_message(chat_id=u[0], text=f"📢 <b>ADMIN :</b>\n\n{msg}", parse_mode='HTML')
        except: pass
    await update.message.reply_text("✅ Envoyé.")

# ==========================================
# 🚀 DÉMARRAGE
# ==========================================
async def setup_commands(app):
    await app.bot.set_my_commands([
        BotCommand("start", "🏠 Menu principal"),
        BotCommand("analyser", "🔍 Analyse"),
        BotCommand("suivre", "👀 Watchlist"),
        BotCommand("audit", "🛡️ Audit"),
        BotCommand("alerte", "🔔 Alerte prix")
    ])

def main():
    init_db()
    
    # --- RENDER WEB SERVER ---
    keep_alive()
    
    app = Application.builder().token(TOKEN).post_init(setup_commands).build()
    
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("analyser", analyze_crypto_command))
    app.add_handler(CommandHandler("broadcast", broadcast))
    app.add_handler(CallbackQueryHandler(button_handler))

    print("📊 MansaCrypt Pro est prêt pour Render !")
    app.run_polling()

async def analyze_crypto_command(update, context):
    if not context.args: return await update.message.reply_text("⚠️ /analyser <nom>")
    p = await search_crypto(context.args[0])
    if not p: return
    attr = p[0]['attributes']
    text = f"📊 <b>{attr['name']}</b>\nPrix : ${float(attr.get('base_token_price_usd',0)):.6f}"
    await update.message.reply_text(text, parse_mode='HTML')

if __name__ == "__main__":
    main()
