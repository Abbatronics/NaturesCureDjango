p = 'templates/base.html'
s = open(p, encoding='utf-8').read()

# 1. Badge style
if '#chatBadge' not in s:
    anchor = "#chatBox{position:fixed;"
    assert anchor in s
    css = "#chatBadge{position:absolute;top:-4px;right:-4px;background:#e53935;color:#fff;font-size:12px;font-weight:800;min-width:22px;height:22px;border-radius:999px;display:none;align-items:center;justify-content:center;padding:0 6px;border:2px solid #fff;box-shadow:0 2px 6px rgba(0,0,0,.35);line-height:1}\n"
    s = s.replace(anchor, css + anchor, 1)

# 2. Badge element inside the chat icon
old = '<div id="chatIcon" onclick="toggleChat()"><i class="fa-solid fa-comments"></i></div>'
new = '<div id="chatIcon" onclick="toggleChat()"><i class="fa-solid fa-comments"></i><span id="chatBadge">1</span></div>'
if 'id="chatBadge"' not in s:
    assert old in s
    s = s.replace(old, new, 1)

# 3. Opening the chat clears the pill
old = "  if(willOpen) ncWelcome();"
new = """  if(willOpen){
    var badge=document.getElementById('chatBadge');
    if(badge) badge.style.display='none';
    ncWelcome();
  }"""
if 'badge.style.display' not in s:
    assert old in s
    s = s.replace(old, new, 1)

# 4. Show the pill on every home page visit
if 'ncShowWelcomeBadge' not in s:
    anchor = "function ncPagePing(){"
    assert anchor in s
    js = """function ncShowWelcomeBadge(){
  var path = window.location.pathname;
  var isHome = (path === '/' || path === '/store/' || path === '/store');
  if(!isHome) return;
  var badge = document.getElementById('chatBadge');
  if(badge) badge.style.display = 'flex';
}
ncShowWelcomeBadge();
"""
    s = s.replace(anchor, js + anchor, 1)

open(p, 'w', encoding='utf-8').write(s)
print('badge ok')
