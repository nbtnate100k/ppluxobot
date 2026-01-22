import logging
import json
import random
import string
import os
import re
import html
from datetime import datetime
from typing import Dict, List, Optional

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, ContextTypes, CallbackQueryHandler
from telegram.constants import ParseMode

# Enable logging
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)
logger = logging.getLogger(__name__)

# Configuration
BOT_TOKEN = os.getenv("BOT_TOKEN", "8480830954:AAGI3tK2hnYuOBgaf6FRhaEwmBmwTvGv6uY")
CHANNEL_USERNAME = "@pluxo_official"
OWNER_ID = 7173346586

# Data storage files
ADMINS_FILE = "admins.json"
SELLERS_FILE = "sellers.json"
STOCK_FILE = "shop_stock.json"
KEYS_FILE = "keys.json"
REDEEMED_FILE = "redeemed.json"

def generate_key(length=16):
    """Generate a random alphanumeric key"""
    chars = string.ascii_uppercase + string.digits
    return ''.join(random.choice(chars) for _ in range(length))

def load_json(filename, default):
    """Load JSON data from file"""
    try:
        with open(filename, 'r', encoding='utf-8-sig') as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except json.JSONDecodeError:
        return default

def save_json(filename, data):
    """Save data to JSON file"""
    with open(filename, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2)

def load_data():
    """Load all data from files"""
    return {
        'admins': load_json(ADMINS_FILE, [OWNER_ID, 7909346512]),
        'sellers': load_json(SELLERS_FILE, [OWNER_ID, 7909346512]),
        'stock': load_json(STOCK_FILE, {}),  # {seller_id: [{card_info}]}
        'keys': load_json(KEYS_FILE, {}),     # {key: {card_info, seller_id, price}}
        'redeemed': load_json(REDEEMED_FILE, {})  # {key: {card_info, buyer_id, time}}
    }

def save_admins(admins):
    save_json(ADMINS_FILE, admins)

def save_sellers(sellers):
    save_json(SELLERS_FILE, sellers)

def save_stock(stock):
    save_json(STOCK_FILE, stock)

def save_keys(keys):
    save_json(KEYS_FILE, keys)

def save_redeemed(redeemed):
    save_json(REDEEMED_FILE, redeemed)

def is_admin(user_id: int, admins_list: List[int]) -> bool:
    return user_id in admins_list

def is_seller(user_id: int, sellers_list: List[int]) -> bool:
    return user_id in sellers_list

def escape_html(text: str) -> str:
    return html.escape(str(text))

def mask_card(card_number: str) -> str:
    """Mask card number showing first 6 and last 4 digits"""
    if len(card_number) >= 10:
        return card_number[:6] + "******" + card_number[-4:]
    return card_number

def parse_bulk_cards(text: str) -> List[Dict]:
    """Parse bulk pipe-delimited cards (card|mm|yyyy|cvv)"""
    cards = []
    lines = text.strip().split('\n')
    
    for line in lines:
        line = line.strip()
        if not line:
            continue
        
        # Match: 5355851164846467|02|2026|358
        match = re.match(r'^(\d{15,16})\|(\d{1,2})\|(\d{4})\|(\d{3,4})$', line)
        if match:
            card_number = match.group(1)
            exp_month = match.group(2).zfill(2)
            exp_year = match.group(3)
            cvv = match.group(4)
            
            if len(card_number) == 15:
                card_number = '0' + card_number
            
            cards.append({
                'card_number': card_number,
                'exp_month': exp_month,
                'exp_year': exp_year,
                'cvv': cvv,
                'full_text': f"{card_number}|{exp_month}|{exp_year}|{cvv}",
                'name': '',
                'address': '',
                'city_state_zip': '',
                'country': ''
            })
    
    return cards

def parse_multiline_cards(text: str) -> List[Dict]:
    """Parse multi-line cards with address info (card exp cvv + 4 lines of info)"""
    cards = []
    lines = text.strip().split('\n')
    
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if not line:
            i += 1
            continue
        
        # Match: 4145670692391812 01/29 651
        match = re.match(r'^(\d{15,16})\s+(\d{2})/(\d{2})\s+(\d{3,4})$', line)
        if match:
            card_number = match.group(1)
            exp_month = match.group(2)
            exp_year_short = match.group(3)
            cvv = match.group(4)
            
            # Convert 2-digit year to 4-digit
            exp_year = '20' + exp_year_short
            
            if len(card_number) == 15:
                card_number = '0' + card_number
            
            # Get next 4 lines for address info
            name = lines[i + 1].strip() if i + 1 < len(lines) else ''
            address = lines[i + 2].strip() if i + 2 < len(lines) else ''
            city_state_zip = lines[i + 3].strip() if i + 3 < len(lines) else ''
            country = lines[i + 4].strip() if i + 4 < len(lines) else ''
            
            full_text = f"{card_number} {exp_month}/{exp_year_short} {cvv}\n{name}\n{address}\n{city_state_zip}\n{country}"
            
            cards.append({
                'card_number': card_number,
                'exp_month': exp_month,
                'exp_year': exp_year,
                'cvv': cvv,
                'full_text': full_text,
                'name': name,
                'address': address,
                'city_state_zip': city_state_zip,
                'country': country
            })
            
            i += 5  # Skip to next card block
            continue
        
        i += 1
    
    return cards

def parse_all_formats(text: str) -> List[Dict]:
    """Try both card formats and return parsed cards"""
    # Try pipe format first
    cards = parse_bulk_cards(text)
    if cards:
        return cards
    
    # Try multi-line format
    cards = parse_multiline_cards(text)
    if cards:
        return cards
    
    return []

# ==================== START COMMAND ====================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Send welcome message"""
    data = context.bot_data
    user = update.effective_user
    user_id = user.id
    
    if is_admin(user_id, data['admins']):
        welcome_text = (
            f"👋 Welcome Admin {escape_html(user.full_name)}!\n\n"
            f"🔑 <b>Admin Commands:</b>\n"
            f"/addseller [user_id] - Add a seller\n"
            f"/removeseller [user_id] - Remove a seller\n"
            f"/listsellers - View all sellers\n"
            f"/viewallstock - View all sellers' stock\n"
            f"/allkeys - View all active keys\n"
            f"/stats - Bot statistics\n\n"
            f"📦 <b>Stock Commands:</b>\n"
            f"/stock [price] [cards] - Add stock with keys\n"
            f"/mystock - View your stock only\n\n"
            f"🛒 <b>Buyer Commands:</b>\n"
            f"/redeem [KEY] - Redeem a card with key"
        )
    elif is_seller(user_id, data['sellers']):
        welcome_text = (
            f"👋 Welcome Seller {escape_html(user.full_name)}!\n\n"
            f"📦 <b>Stock Commands:</b>\n"
            f"/stock [price] [cards] - Add stock with keys\n"
            f"/mystock - View your stock only\n\n"
            f"🛒 <b>Buyer Commands:</b>\n"
            f"/redeem [KEY] - Redeem a card with key"
        )
    else:
        welcome_text = (
            f"👋 Welcome {escape_html(user.full_name)}!\n\n"
            f"🛒 <b>Commands:</b>\n"
            f"/redeem [KEY] - Redeem a card with key\n"
            f"/start - Show this message\n\n"
            f"Join {CHANNEL_USERNAME} for updates!"
        )
    
    await update.message.reply_html(welcome_text)

# ==================== STOCK COMMAND ====================

async def stock(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Add stock with price and generate keys: /stock [price] [cards]"""
    data = context.bot_data
    user_id = update.effective_user.id
    
    if not is_seller(user_id, data['sellers']) and not is_admin(user_id, data['admins']):
        await update.message.reply_text("❌ You are not authorized to add stock.")
        return
    
    message_text = update.message.text
    
    # Parse: /stock 15 cards... (without /bulk)
    # Handle both "/stock 15 card" and "/stock 15\ncard" formats
    lines = message_text.split('\n', 1)
    first_line = lines[0].strip()
    
    # Extract price from first line
    first_line_parts = first_line.split()
    if len(first_line_parts) < 2 or not first_line_parts[1].replace('.', '').isdigit():
        await update.message.reply_html(
            "📦 <b>Stock Command Usage:</b>\n\n"
            "<b>Format 1 (Pipe):</b>\n"
            "<code>/stock 15\n"
            "5355851164846467|02|2026|358\n"
            "5355851675248468|02|2026|737</code>\n\n"
            "<b>Format 2 (Multi-line with address):</b>\n"
            "<code>/stock 15\n"
            "4145670692391812 01/29 651\n"
            "Jonica Somaguera\n"
            "5541 Windemere Cir\n"
            "Trinity, NO  37370\n"
            "United States</code>"
        )
        return
    
    price = float(first_line_parts[1])
    
    # Get cards text (everything after price on first line, or all subsequent lines)
    if len(first_line_parts) > 2:
        # Cards on same line as price
        cards_text = ' '.join(first_line_parts[2:])
    elif len(lines) > 1:
        # Cards on new lines
        cards_text = lines[1]
    else:
        cards_text = ""
    
    # Parse cards (try both formats)
    parsed_cards = parse_all_formats(cards_text)
    
    if not parsed_cards:
        await update.message.reply_text(
            "❌ No valid cards found!\n\n"
            "Supported formats:\n"
            "1. Pipe: 5355851675248468|02|2026|737\n"
            "2. Multi-line:\n"
            "4145670692391812 01/29 651\n"
            "Name\nAddress\nCity State Zip\nCountry"
        )
        return
    
    # Initialize seller's stock if needed
    seller_id_str = str(user_id)
    if seller_id_str not in data['stock']:
        data['stock'][seller_id_str] = []
    
    # Generate keys and add to stock
    generated_keys = []
    for card in parsed_cards:
        key = generate_key()
        
        # Ensure unique key
        while key in data['keys']:
            key = generate_key()
        
        # Use consistent format with existing data
        card_entry = {
            'card': card['card_number'],
            'expiry': card['exp_month'],
            'cvv': card['cvv'],
            'price': price,
            'key': key,
            'added_at': datetime.now().isoformat(),
            'redeemed': False,
            'full_info': card['full_text'],
            'exp_year': card['exp_year']
        }
        
        # Add extra address fields if present
        if card.get('name'):
            card_entry['name'] = card['name']
        if card.get('address'):
            card_entry['address'] = card['address']
        if card.get('city_state_zip'):
            card_entry['city_state_zip'] = card['city_state_zip']
        if card.get('country'):
            card_entry['country'] = card['country']
        
        # Add to seller's stock
        data['stock'][seller_id_str].append(card_entry)
        
        # Add to keys lookup with seller_id
        key_entry = card_entry.copy()
        key_entry['seller_id'] = user_id
        data['keys'][key] = key_entry
        
        generated_keys.append({
            'masked': mask_card(card['card_number']),
            'key': key
        })
    
    # Save data
    save_stock(data['stock'])
    save_keys(data['keys'])
    
    # Build response
    response = f"✅ Added {len(parsed_cards)} cards at ${price} each!\n\n"
    response += "🔑 <b>Generated Keys:</b>\n\n"
    
    for item in generated_keys:
        response += f"<code>{item['masked']}</code>\n└ Key: <code>{item['key']}</code>\n\n"
    
    # Count total stock for this seller (only non-redeemed)
    seller_stock = data['stock'].get(seller_id_str, [])
    active_stock = [c for c in seller_stock if not c.get('redeemed', False)]
    response += f"📊 Your total stock: {len(active_stock)} cards"
    
    await update.message.reply_html(response)

# ==================== REDEEM COMMAND ====================

async def redeem(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Redeem a card using a key"""
    data = context.bot_data
    user_id = update.effective_user.id
    user_name = update.effective_user.full_name
    
    if not context.args:
        await update.message.reply_text("Usage: /redeem [KEY]\nExample: /redeem HM6ABOFE0Z14JRXP")
        return
    
    key = context.args[0].upper()
    
    # Check if key exists and not already redeemed
    if key not in data['keys']:
        await update.message.reply_text("❌ Invalid key!")
        return
    
    card_info = data['keys'][key]
    
    # Check if already redeemed
    if card_info.get('redeemed', False):
        await update.message.reply_text("❌ This key has already been redeemed!")
        return
    
    # Get card info
    seller_id = card_info.get('seller_id', OWNER_ID)
    price = card_info.get('price', 0)
    card_number = card_info.get('card', card_info.get('card_number', ''))
    
    # Get full card text
    full_text = card_info.get('full_info', card_info.get('full_text', ''))
    if not full_text:
        # Build from components
        exp = card_info.get('expiry', card_info.get('exp_month', ''))
        exp_year = card_info.get('exp_year', '')
        cvv = card_info.get('cvv', '')
        if exp_year and len(exp_year) == 4:
            full_text = f"{card_number}|{exp}|{exp_year}|{cvv}"
        else:
            full_text = f"{card_number} {exp} {cvv}"
    
    # Mark as redeemed in keys
    data['keys'][key]['redeemed'] = True
    data['keys'][key]['redeemed_by'] = user_id
    data['keys'][key]['redeemed_at'] = datetime.now().isoformat()
    
    # Mark as redeemed in seller's stock
    seller_id_str = str(seller_id)
    if seller_id_str in data['stock']:
        for card in data['stock'][seller_id_str]:
            if card.get('key') == key:
                card['redeemed'] = True
                card['redeemed_by'] = user_id
                card['redeemed_at'] = datetime.now().isoformat()
                break
    
    # Add to redeemed log
    redeem_time = datetime.now().isoformat()
    data['redeemed'][key] = {
        'card_info': card_info,
        'buyer_id': user_id,
        'buyer_name': user_name,
        'redeem_time': redeem_time
    }
    
    # Save all data
    save_keys(data['keys'])
    save_stock(data['stock'])
    save_redeemed(data['redeemed'])
    
    # Send card to user
    await update.message.reply_html(
        f"✅ <b>Key Redeemed Successfully!</b>\n\n"
        f"💳 <b>Your Card:</b>\n"
        f"<code>{full_text}</code>\n\n"
        f"💰 Value: ${price}\n"
        f"⏰ Redeemed: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
    )
    
    # Notify seller/admins
    for admin_id in data['admins']:
        try:
            await context.bot.send_message(
                chat_id=admin_id,
                text=f"🔔 <b>Card Redeemed!</b>\n\n"
                     f"Key: <code>{key}</code>\n"
                     f"Card: {mask_card(card_number)}\n"
                     f"Buyer ID: <code>{user_id}</code>\n"
                     f"Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
                parse_mode=ParseMode.HTML
            )
        except Exception as e:
            logger.error(f"Failed to notify admin {admin_id}: {e}")

# ==================== MYSTOCK COMMAND ====================

async def mystock(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """View your own stock"""
    data = context.bot_data
    user_id = update.effective_user.id
    
    if not is_seller(user_id, data['sellers']) and not is_admin(user_id, data['admins']):
        await update.message.reply_text("❌ You are not a seller.")
        return
    
    seller_stock = data['stock'].get(str(user_id), [])
    # Filter out redeemed cards
    active_stock = [c for c in seller_stock if not c.get('redeemed', False)]
    
    if not active_stock:
        await update.message.reply_text("📭 You have no stock.")
        return
    
    response = f"📦 <b>Your Stock:</b> {len(active_stock)} cards\n\n"
    
    for i, card in enumerate(active_stock[:20], 1):
        card_num = card.get('card', card.get('card_number', 'Unknown'))
        price = card.get('price', 0)
        key = card.get('key', 'N/A')
        response += f"{i}. <code>{mask_card(card_num)}</code> ${price}\n"
        response += f"   Key: <code>{key}</code>\n"
    
    if len(active_stock) > 20:
        response += f"\n... and {len(active_stock) - 20} more cards"
    
    await update.message.reply_html(response)

# ==================== VIEWALLSTOCK COMMAND ====================

async def viewallstock(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """View all sellers' stock (admin only)"""
    data = context.bot_data
    user_id = update.effective_user.id
    
    if not is_admin(user_id, data['admins']):
        await update.message.reply_text("❌ Admin only command.")
        return
    
    if not data['stock']:
        await update.message.reply_text("📭 No stock available.")
        return
    
    response = "📊 <b>All Stock Overview:</b>\n\n"
    total_cards = 0
    
    for seller_id_str, cards in data['stock'].items():
        # Filter out redeemed cards
        active_cards = [c for c in cards if not c.get('redeemed', False)]
        if active_cards:
            response += f"<b>Seller {seller_id_str}:</b> {len(active_cards)} cards available\n"
            for card in active_cards[:5]:
                card_num = card.get('card', card.get('card_number', 'Unknown'))
                price = card.get('price', 0)
                response += f"  └ <code>{mask_card(card_num)}</code> | ${price}\n"
            if len(active_cards) > 5:
                response += f"  └ ... and {len(active_cards) - 5} more\n"
            response += "\n"
            total_cards += len(active_cards)
    
    if total_cards == 0:
        await update.message.reply_text("📭 No stock available.")
        return
    
    response += f"📊 <b>Total Available:</b> {total_cards} cards"
    
    await update.message.reply_html(response)

# ==================== ALLKEYS COMMAND ====================

async def allkeys(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """View all active keys (admin only)"""
    data = context.bot_data
    user_id = update.effective_user.id
    
    if not is_admin(user_id, data['admins']):
        await update.message.reply_text("❌ Admin only command.")
        return
    
    # Filter only non-redeemed keys
    active_keys = {k: v for k, v in data['keys'].items() if not v.get('redeemed', False)}
    
    if not active_keys:
        await update.message.reply_text("📭 No active keys.")
        return
    
    response = f"🔑 <b>Active Keys:</b> {len(active_keys)}\n\n"
    
    for i, (key, card_info) in enumerate(list(active_keys.items())[:30], 1):
        card_num = card_info.get('card', card_info.get('card_number', 'Unknown'))
        price = card_info.get('price', 0)
        response += f"{i}. <code>{key}</code>\n"
        response += f"   {mask_card(card_num)} ${price}\n"
    
    if len(active_keys) > 30:
        response += f"\n... and {len(active_keys) - 30} more keys"
    
    await update.message.reply_html(response)

# ==================== SELLER MANAGEMENT ====================

async def addseller(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Add a seller (admin only)"""
    data = context.bot_data
    user_id = update.effective_user.id
    
    if not is_admin(user_id, data['admins']):
        await update.message.reply_text("❌ Admin only command.")
        return
    
    if not context.args:
        await update.message.reply_text("Usage: /addseller [user_id]")
        return
    
    try:
        new_seller_id = int(context.args[0])
        if new_seller_id not in data['sellers']:
            data['sellers'].append(new_seller_id)
            save_sellers(data['sellers'])
            await update.message.reply_text(f"✅ Added seller: {new_seller_id}")
        else:
            await update.message.reply_text("❌ User is already a seller.")
    except ValueError:
        await update.message.reply_text("❌ Invalid user ID.")

async def removeseller(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Remove a seller (admin only)"""
    data = context.bot_data
    user_id = update.effective_user.id
    
    if not is_admin(user_id, data['admins']):
        await update.message.reply_text("❌ Admin only command.")
        return
    
    if not context.args:
        await update.message.reply_text("Usage: /removeseller [user_id]")
        return
    
    try:
        seller_id = int(context.args[0])
        if seller_id in data['sellers']:
            data['sellers'].remove(seller_id)
            save_sellers(data['sellers'])
            await update.message.reply_text(f"✅ Removed seller: {seller_id}")
        else:
            await update.message.reply_text("❌ User is not a seller.")
    except ValueError:
        await update.message.reply_text("❌ Invalid user ID.")

async def listsellers(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """List all sellers (admin only)"""
    data = context.bot_data
    user_id = update.effective_user.id
    
    if not is_admin(user_id, data['admins']):
        await update.message.reply_text("❌ Admin only command.")
        return
    
    if not data['sellers']:
        await update.message.reply_text("📭 No sellers registered.")
        return
    
    response = f"👥 <b>Sellers:</b> {len(data['sellers'])}\n\n"
    for seller_id in data['sellers']:
        seller_cards = data['stock'].get(str(seller_id), [])
        stock_count = len([c for c in seller_cards if not c.get('redeemed', False)])
        response += f"• <code>{seller_id}</code> - {stock_count} cards\n"
    
    await update.message.reply_html(response)

# ==================== STATS COMMAND ====================

async def stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show bot statistics (admin only)"""
    data = context.bot_data
    user_id = update.effective_user.id
    
    if not is_admin(user_id, data['admins']):
        await update.message.reply_text("❌ Admin only command.")
        return
    
    # Count only non-redeemed stock
    total_stock = 0
    for cards in data['stock'].values():
        total_stock += len([c for c in cards if not c.get('redeemed', False)])
    
    # Count only non-redeemed keys
    active_keys = len([k for k, v in data['keys'].items() if not v.get('redeemed', False)])
    total_redeemed = len(data['redeemed'])
    total_sellers = len(data['sellers'])
    
    response = (
        f"📊 <b>Bot Statistics</b>\n\n"
        f"👑 Admins: {len(data['admins'])}\n"
        f"👥 Sellers: {total_sellers}\n"
        f"📦 Total Stock: {total_stock} cards\n"
        f"🔑 Active Keys: {active_keys}\n"
        f"✅ Total Redeemed: {total_redeemed}\n"
    )
    
    await update.message.reply_html(response)

# ==================== ADDADMIN COMMAND ====================

async def addadmin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Add a new admin"""
    data = context.bot_data
    user_id = update.effective_user.id
    
    if user_id != OWNER_ID:
        await update.message.reply_text("❌ Only owner can add admins.")
        return
    
    if not context.args:
        await update.message.reply_text("Usage: /addadmin [user_id]")
        return
    
    try:
        new_admin_id = int(context.args[0])
        if new_admin_id not in data['admins']:
            data['admins'].append(new_admin_id)
            save_admins(data['admins'])
            await update.message.reply_text(f"✅ Added admin: {new_admin_id}")
        else:
            await update.message.reply_text("❌ User is already an admin.")
    except ValueError:
        await update.message.reply_text("❌ Invalid user ID.")

# ==================== ERROR HANDLER ====================

async def error_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Log errors"""
    logger.error(f"Update {update} caused error {context.error}")

async def post_init(application: Application):
    """Initialize bot data after startup"""
    data = load_data()
    application.bot_data.update(data)
    
    logger.info(f"✅ Loaded {len(data['admins'])} admins")
    logger.info(f"✅ Loaded {len(data['sellers'])} sellers")
    logger.info(f"✅ Loaded {len(data['keys'])} active keys")
    logger.info(f"✅ Loaded {len(data['redeemed'])} redeemed keys")

# ==================== MAIN FUNCTION ====================

def main():
    """Start the bot."""
    application = Application.builder().token(BOT_TOKEN).post_init(post_init).build()
    
    # User commands
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("redeem", redeem))
    
    # Seller commands
    application.add_handler(CommandHandler("stock", stock))
    application.add_handler(CommandHandler("mystock", mystock))
    
    # Admin commands
    application.add_handler(CommandHandler("viewallstock", viewallstock))
    application.add_handler(CommandHandler("allkeys", allkeys))
    application.add_handler(CommandHandler("stats", stats))
    application.add_handler(CommandHandler("addadmin", addadmin))
    application.add_handler(CommandHandler("addseller", addseller))
    application.add_handler(CommandHandler("removeseller", removeseller))
    application.add_handler(CommandHandler("listsellers", listsellers))
    
    # Add error handler
    application.add_error_handler(error_handler)
    
    # Start the bot
    print("🤖 PluxoShopBot is starting...")
    print(f"📢 Channel: {CHANNEL_USERNAME}")
    print(f"👑 Owner ID: {OWNER_ID}")
    print("🔑 Key-based card shop system")
    print("Bot is running. Press Ctrl+C to stop.")
    
    application.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
