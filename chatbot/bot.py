import re, difflib

SYNONYMS = {
    'glowing skin': ['glow', 'glowing', 'skin', 'face', 'beauty', 'fair', 'bright', 'clear'],
    'weight loss': ['weight', 'slim', 'fat', 'lose', 'belly', 'stomach', 'flat', 'diet'],
    'hair growth': ['hair', 'bald', 'edges', 'falling', 'grow'],
    'energy': ['energy', 'strong', 'stamina', 'tired', 'weak', 'performance'],
    'immune support': ['immune', 'sick', 'cold', 'cough', 'flu'],
}

GENERIC = ['tea', 'coffee', 'oil', 'cream', 'capsule', 'tablet', 'powder', 'juice', 'soap', 'supplement', 'the', 'for', 'and', 'please', 'pls']

# ===== YOUR EXISTING CART PAGE - NO NEW PAGE =====
CART_URL = "/store/cart/"
CART_LINK_TEXT = "Click here to view your Cart & Checkout -> /store/cart/"

def clean(text):
    text = text.lower().strip()
    text = re.sub(r'[^a-z0-9 @._-]', ' ', text)
    for f in [' only', ' just ', ' alone', ' please', ' pls']:
        text = text.replace(f, ' ')
    text = re.sub(r'\s+', ' ', text)
    return text.strip()

def similarity(a, b):
    return difflib.SequenceMatcher(None, a, b).ratio()

def find_email(text):
    m = re.search(r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}', text)
    if m:
        return m.group(0)
    return None

def is_new_order(message):
    # FIX: "collagen 2" = NEW order, ONLY collagen. Old Moringa must be cleared.
    # "add moringa 5" / "add more" = ADD to existing cart.
    low = (message or '').lower().strip()
    if low.startswith('add ') or low.startswith('add more') or 'also add' in low:
        return False
    return True

def _load_products_from_request(request):
    try:
        from store.models import Product
        qs = Product.objects.all()[:200]
        out = []
        for p in qs:
            out.append({
                'name': getattr(p, 'name', ''),
                'price': float(getattr(p, 'price', 0) or 0),
                'description': getattr(p, 'description', '') or '',
            })
        return out
    except Exception:
        return []

def parse_cart_items(message, products):
    # FIX: Use word-boundary matching, NOT substring matching.
    # OLD: if needle in msg_clean -> "collagen" would match "Moringa Collagen" product too, so Moringa appeared when you asked for Collagen only.
    # NEW: \bcollagen\b matches ONLY Collagen, never Moringa.
    msg_low = message.lower()
    msg_clean = msg_low
    for f in [' only', 'only ', ' just ', ' alone', ' please', ' pls', ' abeg']:
        msg_clean = msg_clean.replace(f, ' ')
    msg_clean = re.sub(r'\s+', ' ', msg_clean).strip()
    found = []
    for p in products:
        pname = (p.get('name') or '').lower().strip()
        if not pname:
            continue
        short = ' '.join(pname.split()[:2])
        matched = False
        for needle in [pname, short]:
            if not needle or len(needle) < 3:
                continue
            # Word-boundary match: "collagen" must be a whole word, not part of another product name
            pattern = r'\b' + re.escape(needle) + r'\b'
            if re.search(pattern, msg_clean):
                after = msg_clean.split(needle, 1)[1][:20] if needle in msg_clean else ''
                m = re.search(r'\s*x?\s*(\d+)', after)
                qty = int(m.group(1)) if m else 1
                if qty < 1: qty = 1
                if qty > 100: qty = 100
                if not any(f['name'] == p.get('name') for f in found):
                    found.append({'name': p.get('name'), 'price': float(p.get('price') or 0), 'qty': qty})
                matched = True
                break
        # If full name did not match, do NOT fall back to single-word match.
        # That fallback is what caused Moringa to appear when you typed Collagen.
    return found

def cart_text(cart):
    if not cart:
        return "Your cart is empty."
    lines = []
    total = 0
    for it in cart:
        sub = it['price'] * it['qty']
        total += sub
        lines.append(f"{it['name']} x{it['qty']} = N{sub:,.0f}")
    return "\n".join(lines) + f"\nTotal: N{total:,.0f}"

def get_bot_response(message, products=None, last_product=None, last_action=None):
    request = None
    if products is not None and hasattr(products, 'session'):
        request = products
        try:
            last_product = request.session.get('chatbot_last_product')
            last_action = request.session.get('chatbot_last_action')
        except:
            pass
        products = _load_products_from_request(request)
    if products is None:
        products = []
    if isinstance(last_product, str) and last_product:
        for p in products:
            if p.get('name') == last_product:
                last_product = p
                break
        else:
            last_product = {'name': last_product, 'price': 0, 'description': ''}

    original = message.strip()
    msg = clean(message)

    if not msg:
        return "How may I help you? Please tell me the product name or what you are looking for.", last_product, None

    if last_action in ['asked_name', 'asked_phone', 'asked_address', 'asked_email', 'asked_email_done']:
        last_action = None

    if msg in ['pay now', 'pay', 'i want to pay', 'checkout', 'check out', 'i want to checkout', 'proceed to pay', 'checkout now', 'view cart', 'show cart', 'go to cart', 'cart']:
        return f"Great! Your items are already in your cart.\n\n{CART_LINK_TEXT}\n\nOn that page you can write your delivery address, choose your delivery state, and pay. If you are not logged in, it will ask you to login first.", last_product, None

    if msg in ['i want to order', 'i want order', 'i wan order', 'i want to buy', 'i want buy', 'want to order', 'order', 'order now', 'i want to order it', 'place order', 'i want to place order', 'how to order', 'how do i order']:
        return "Sure! What do you want to order? You can order many at once. Example: Collagen 10, Vitamin C 2, Moringa 5", last_product, None

    if any(w in msg.split() for w in ['hello', 'hi', 'hey', 'good', 'morning', 'afternoon', 'evening']):
        return "Hello and welcome to NaturesCure. How may I assist you today?", last_product, None
    if msg in ['how are you', 'how are you doing', 'how is business', 'how is it going']:
        return "I am doing very well, thank you for asking. How may I assist you with your order today?", last_product, None
    if 'who are you' in msg or 'your name' in msg:
        return "I am the NaturesCure Assistant. I can help you choose products. When you are ready, I will send you to your Cart Page to checkout.", last_product, None
    if 'thank' in msg:
        return "You are most welcome. Is there anything else I can help you with?", last_product, None
    if 'discount' in msg or 'cheap' in msg or 'promo' in msg or 'offer' in msg:
        return "We currently have special prices on our best sellers. Please tell me which product you are interested in, and I will confirm the best available price for you.", last_product, None
    if msg in ['thanks', 'thank you', 'ok thanks', 'bye', 'goodbye']:
        return "You are most welcome. Please feel free to chat with us anytime you need assistance. Have a wonderful day.", last_product, None

    if msg in ['yes', 'yes please', 'yeah', 'yea', 'ok', 'okay', 'yes i want', 'sure', 'yep', 'i want', 'i want it']:
        if last_action == 'asked_another':
            return "Great! What else are you looking for? You can say: Collagen 10, Vitamin C 2", None, 'asked_what_else'
        if last_product:
            return f"Perfect! You would like {last_product['name']}. How many do you want? Example: {last_product['name']} 5. When you are done, type 'checkout' and I will send you to your Cart Page.", last_product, 'asked_order'
        return "Great! What do you want to order? Example: Collagen 10, Vitamin C 2", last_product, None

    if msg in ['no', 'nope', 'not now', 'no thanks', 'no thank you', 'cancel', 'cancel order', 'i dont want again', 'i don t want again', 'leave it', 'stop']:
        return "No problem, I have cancelled the order. What would you like instead? Please tell me the product name.", None, 'asked_what_else'
    if msg.startswith('no ') or msg.startswith('not '):
        corrected = msg.replace('not that one', '').replace('not that', '').replace('not', '').replace('no', '').strip()
        if corrected:
            return f"I apologize, that is not the correct one. We do not currently have '{corrected}' in stock. What do you need it for? Glowing skin, weight loss, hair growth, or energy?", None, 'asked_what_else'
        return "Understood, that is not the one. What would you like instead?", None, 'asked_what_else'

    if any(w in msg for w in ['pay', 'payment', 'transfer', 'account number', 'bank', 'paystack']):
        return f"We accept payment via Paystack (card or bank transfer) and Pay on Delivery. To pay, type 'checkout' and I will send you to your Cart Page:\n{CART_LINK_TEXT}\nThere you will write your address, choose your state, and pay.", last_product, None
    if any(w in msg for w in ['deliver', 'delivery', 'ship', 'send', 'location', 'shop', 'store']):
        return "Yes, we deliver to all parts of Lagos and Nigeria. Delivery within Lagos takes 1-2 days, while delivery outside Lagos takes 2-4 days. On the Cart Page you can choose your delivery state.", last_product, None
    if any(w in msg for w in ['number', 'phone', 'whatsapp', 'call', 'contact']):
        return "You can chat with us here for your order, or visit our Contact page for our WhatsApp number. What would you like to order?", last_product, None

    msg_words = [w for w in msg.split() if len(w) > 1]
    best = None
    best_score = 0
    for p in products:
        pname = clean(p.get('name') or '')
        if not pname:
            continue
        phrase_score = similarity(msg, pname)
        specific_msg = [w for w in msg_words if w not in GENERIC]
        specific_prod = [w for w in pname.split() if w not in GENERIC]
        word_score = len(set(specific_msg) & set(specific_prod))
        fuzzy = 0
        for mw in specific_msg:
            for pw in specific_prod:
                if similarity(mw, pw) > 0.75:
                    fuzzy += 1
                    break
        total = word_score * 2 + fuzzy + (phrase_score if phrase_score > 0.6 else 0)
        if total > best_score:
            best_score = total
            best = p

    if best and best_score >= 2:
        p = best
        if any(w in msg for w in ['how much', 'price', 'cost', 'amount']):
            return f"{p['name']} costs N{p['price']:,.0f} per one. How many do you want? Example: {p['name']} 5. Or you can add many: Collagen 10, Vitamin C 2", p, 'asked_order'
        return f"{p['name']} costs N{p['price']:,.0f} per one. How many do you want? Example: {p['name']} 5", p, 'asked_order'

    found_category = None
    for cat, words in SYNONYMS.items():
        if any(w in msg for w in words):
            found_category = cat
            break
    if found_category:
        matches = []
        for p in products:
            hay = ((p.get('name') or '') + ' ' + (p.get('description') or '')).lower()
            if any(w in hay for w in SYNONYMS[found_category]):
                matches.append(p)
        if matches:
            text = f"For {found_category}, I recommend: " + ", ".join([f"{p['name']} (N{p['price']:,.0f})" for p in matches[:3]])
            return text + ". Which one and how many? Example: Collagen 2", matches[0], 'asked_order'
        return f"For {found_category}, please check our shop page for available products. What is your budget?", last_product, None

    question_words = ['what', 'how', 'why', 'when', 'where', 'is', 'do', 'can', 'you', 'have', 'good', 'for', 'my', 'me', 'i', 'want', 'need', 'tell', 'show']
    is_product_like = 1 <= len(msg_words) <= 4 and not any(w in question_words for w in msg_words)
    if is_product_like:
        if products:
            alt = ", ".join([f"{p['name']} (N{p['price']:,.0f})" for p in products[:3]])
            return f"I am sorry, we do not currently have '{original}' in stock. However, we have these best sellers: {alt}. Which one and how many would you like? Example: Collagen 2", None, 'asked_what_else'
        return f"I am sorry, we do not currently have '{original}' in stock. What do you need it for? Glowing skin, weight loss, hair growth, or energy?", None, 'asked_what_else'

    return "I can assist you with product prices, recommendations, and sending you to your Cart Page to checkout. For example, you can ask: 'How much is Moringa Tea?', 'Collagen 10, Vitamin C 2', or 'Do you deliver to Abuja?'. What are you looking for?", last_product, None