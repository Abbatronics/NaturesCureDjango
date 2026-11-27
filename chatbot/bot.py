import re, difflib

SYNONYMS = {
    'glowing skin': ['glow', 'glowing', 'skin', 'face', 'beauty', 'fair', 'bright', 'clear'],
    'weight loss': ['weight', 'slim', 'fat', 'lose', 'belly', 'stomach', 'flat', 'diet'],
    'hair growth': ['hair', 'bald', 'edges', 'falling', 'grow'],
    'energy': ['energy', 'strong', 'stamina', 'tired', 'weak', 'performance'],
    'immune support': ['immune', 'sick', 'cold', 'cough', 'flu'],
}

GENERIC = ['tea', 'coffee', 'oil', 'cream', 'capsule', 'tablet', 'powder', 'juice', 'soap', 'vitamin', 'supplement', 'the', 'for', 'and', 'please', 'pls']

def clean(text):
    text = text.lower().strip()
    text = re.sub(r'[^a-z0-9 @._-]', ' ', text)
    text = re.sub(r'\s+', ' ', text)
    return text.strip()

def similarity(a, b):
    return difflib.SequenceMatcher(None, a, b).ratio()

def find_email(text):
    m = re.search(r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}', text)
    if m:
        return m.group(0)
    return None

def _load_products_from_request(request):
    """If views.py passed request instead of products, load products from DB"""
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

def get_bot_response(message, products=None, last_product=None, last_action=None):
    # ===== FIX: Accept BOTH calling styles =====
    # Old views.py: get_bot_response(message, request)
    # Correct: get_bot_response(message, products, last_product, last_action)
    request = None
    if products is not None and hasattr(products, 'session'):
        # Second arg is actually a request object
        request = products
        # Load last_product / last_action from session
        try:
            last_product = request.session.get('chatbot_last_product')
            last_action = request.session.get('chatbot_last_action')
        except:
            pass
        products = _load_products_from_request(request)
    if products is None:
        products = []
    # If last_product came from session as dict, keep it. If it came as string, keep.
    # Normalize last_product if it's a string name
    if isinstance(last_product, str) and last_product:
        # Convert string name to dict so rest of code works
        for p in products:
            if p.get('name') == last_product:
                last_product = p
                break
        else:
            last_product = {'name': last_product, 'price': 0, 'description': ''}

    original = message.strip()
    msg = clean(message)
    email = find_email(original)

    if not msg:
        return "How may I help you? Please tell me the product name or what you are looking for.", last_product, None

    # ===== PAYSTACK: CUSTOMER DON TYPE EMAIL AFTER BOT ASK AM =====
    if email and last_action == 'asked_email' and last_product:
        return f"PAYSTACK_EMAIL:{email}|PRODUCT:{last_product['name']}|AMOUNT:{last_product['price']}", last_product, 'asked_email_done'

    # ===== PAYSTACK: CUSTOMER TYPE EMAIL WITHOUT BOT ASKING =====
    if email and last_product and last_action != 'asked_email_done':
        return f"PAYSTACK_EMAIL:{email}|PRODUCT:{last_product['name']}|AMOUNT:{last_product['price']}", last_product, 'asked_email_done'

    # ===== NEW FIX: "I WANT TO ORDER" - THIS WAS MISSING =====
    # This is your direct-to-order place - keep it, now it works
    if msg in ['i want to order', 'i want order', 'i wan order', 'i want to buy', 'i want buy', 'want to order', 'order', 'order now', 'i want to order it', 'place order', 'i want to place order', 'how to order', 'how do i order']:
        if last_product:
            return f"Perfect! You want to order {last_product['name']} (N{last_product['price']:,.0f}). To pay securely with Paystack, please type your email address and I will send you a payment link. Example: john@gmail.com", last_product, 'asked_email'
        return "Sure! What product do you want to order? Please tell me the product name - e.g. Collagen, Vitamin C, Omega 3.", last_product, None

    # "I want to order + product name" e.g. "i want to order collagen"
    if msg.startswith('i want to order ') or msg.startswith('i want to buy ') or msg.startswith('order '):
        # Let product search below handle it, but remember intent
        # Fall through to product search - it will find product and ask to order
        pass

    # ===== PAYSTACK: CUSTOMER SAY "PAY NOW" =====
    if msg in ['pay now', 'pay', 'i want to pay', 'checkout', 'check out', 'i want to checkout', 'proceed to pay']:
        if last_product:
            return f"Great! To create your secure Paystack payment link for {last_product['name']} (N{last_product['price']:,.0f}), please type your email address. Example: john@gmail.com", last_product, 'asked_email'
        return "Which product would you like to pay for? Please tell me the product name first.", last_product, None

    # 1. GREETING - SHORT PROFESSIONAL WELCOME
    if any(w in msg.split() for w in ['hello', 'hi', 'hey', 'good', 'morning', 'afternoon', 'evening']):
        return "Hello and welcome to NaturesCure. How may I assist you today?", last_product, None

    # 1b. SMALL TALK - BIGGER BRAIN
    if msg in ['how are you', 'how are you doing', 'how is business', 'how is it going']:
        return "I am doing very well, thank you for asking. How may I assist you with your order today?", last_product, None
    if 'who are you' in msg or 'your name' in msg:
        return "I am the NaturesCure Assistant. I can help you with product prices, recommendations, delivery, and payment via Paystack.", last_product, None
    if 'thank' in msg:
        return "You are most welcome. Is there anything else I can help you with?", last_product, None
    if 'discount' in msg or 'cheap' in msg or 'promo' in msg or 'offer' in msg:
        return "We currently have special prices on our best sellers. Please tell me which product you are interested in, and I will confirm the best available price for you.", last_product, None

    # 2. THANKS / BYE
    if msg in ['thanks', 'thank you', 'ok thanks', 'bye', 'goodbye']:
        return "You are most welcome. Please feel free to chat with us anytime you need assistance. Have a wonderful day.", last_product, None

    # 3. YES - WITH CONTEXT (NO LOOP) + PAYSTACK
    if msg in ['yes', 'yes please', 'yeah', 'yea', 'ok', 'okay', 'yes i want', 'sure', 'yep', 'i want', 'i want it']:
        if last_action == 'asked_another':
            return "Great! What else are you looking for? Please tell me the product name or what you need it for.", None, 'asked_what_else'
        if last_action == 'asked_email':
            return "Please type your email address so I can create your secure Paystack payment link. Example: john@gmail.com", last_product, 'asked_email'
        if last_product:
            return f"Perfect! You would like {last_product['name']} (N{last_product['price']:,.0f}). To pay securely with Paystack, please type your email address and I will send you a payment link. Example: john@gmail.com", last_product, 'asked_email'
        return "Great! Which product would you like to order? Please tell me the name.", last_product, None

    # 4. NO / CORRECTION
    if msg in ['no', 'nope', 'not now', 'no thanks', 'no thank you', 'not that', 'not that one']:
        return "No problem. What would you like instead? Please tell me the product name or what you need it for.", None, 'asked_what_else'
    if msg.startswith('no ') or msg.startswith('not '):
        corrected = msg.replace('not that one', '').replace('not that', '').replace('not', '').replace('no', '').strip()
        if corrected:
            return f"I apologize, that is not the correct one. We do not currently have '{corrected}' in stock. What do you need it for? Glowing skin, weight loss, hair growth, or energy? I will recommend an available alternative.", None, 'asked_what_else'
        return "Understood, that is not the one. What would you like instead?", None, 'asked_what_else'

    # 5. PAYMENT / DELIVERY / CONTACT
    if any(w in msg for w in ['pay', 'payment', 'transfer', 'account number', 'bank', 'paystack']):
        if last_product:
            return f"We accept payment via Paystack (card or bank transfer) and Pay on Delivery in Lagos. For {last_product['name']} (N{last_product['price']:,.0f}), just type 'pay now' and then your email, and I will send you a secure Paystack link.", last_product, None
        return "We accept payment via Paystack (card or bank transfer) and Pay on Delivery in Lagos. At checkout, you can select your preferred payment method. Delivery within Lagos takes 1-2 days.", last_product, None
    if any(w in msg for w in ['deliver', 'delivery', 'ship', 'send', 'location', 'address', 'shop', 'store']):
        return "Yes, we deliver to all parts of Lagos and Nigeria. Delivery within Lagos takes 1-2 days, while delivery outside Lagos takes 2-4 days. What is your location?", last_product, None
    if any(w in msg for w in ['number', 'phone', 'whatsapp', 'call', 'contact']):
        return "You can chat with us here for your order, or visit our Contact page for our WhatsApp number. What would you like to order?", last_product, None

    # 6. FIND PRODUCT - FUZZY + SCORE (UNDERSTANDS TYPOS)
    msg_words = [w for w in msg.split() if len(w) > 2]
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
        # If user said "i want to order collagen", go DIRECTLY to order - your direct order place
        if 'order' in msg or 'buy' in msg:
            return f"Perfect! You want to order {p['name']} (N{p['price']:,.0f}). To pay securely with Paystack, please type your email address and I will send you a payment link. Example: john@gmail.com", p, 'asked_email'
        if any(w in msg for w in ['how much', 'price', 'cost', 'amount']):
            return f"{p['name']} costs N{p['price']:,.0f}. Would you like to order it? Please reply 'yes'.", p, 'asked_order'
        return f"{p['name']} costs N{p['price']:,.0f}. It is excellent for your wellness. Would you like to order it?", p, 'asked_order'

    # 7. INTENT - WHAT CUSTOMER NEEDS IT FOR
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
            return text + ". Which one would you like to check?", matches[0], 'asked_order'
        return f"For {found_category}, please check our shop page for available products. What is your budget? I can recommend accordingly.", last_product, None

    # 8. PRODUCT NOT AVAILABLE - HONEST ANSWER
    question_words = ['what', 'how', 'why', 'when', 'where', 'is', 'do', 'can', 'you', 'have', 'good', 'for', 'my', 'me', 'i', 'want', 'need', 'tell', 'show']
    is_product_like = 1 <= len(msg_words) <= 4 and not any(w in question_words for w in msg_words)
    if is_product_like:
        if products:
            alt = ", ".join([f"{p['name']} (N{p['price']:,.0f})" for p in products[:3]])
            return f"I am sorry, we do not currently have '{original}' in stock. However, we have these best sellers: {alt}. Which one would you like to check? Alternatively, please tell me what you need it for.", None, 'asked_what_else'
        return f"I am sorry, we do not currently have '{original}' in stock. What do you need it for? Glowing skin, weight loss, hair growth, or energy?", None, 'asked_what_else'

    # 9. FALLBACK
    return "I can assist you with product prices, recommendations, delivery, and payment via Paystack. For example, you can ask: 'How much is Moringa Tea?', 'What is good for glowing skin?', or 'Do you deliver to Abuja?'. What are you looking for?", last_product, None