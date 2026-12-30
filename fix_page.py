p = 'chatbot/admin.py'
s = open(p, encoding='utf-8').read()

old = """        page = (obj.current_page or '').strip()
        if not page:
            return '-'
"""
new = """        page = (obj.current_page or '').strip()
        if not page:
            return '-'
        # the shop lives under /store/, so /store/ is Home, /store/cart/ is Cart
        if page == '/store' or page == '/store/':
            page = '/'
        elif page.startswith('/store/'):
            page = page[len('/store'):]
"""
assert old in s, 'page_display anchor not found'
if "page.startswith('/store/')" not in s:
    s = s.replace(old, new, 1)
open(p, 'w', encoding='utf-8').write(s)
print('page names fixed')
