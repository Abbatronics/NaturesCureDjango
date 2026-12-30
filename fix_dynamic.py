import os

# ============ 1. VIEWS: page ping endpoint ============
p = 'chatbot/views.py'
s = open(p, encoding='utf-8').read()
if 'def page_ping' not in s:
    anchor = "def live_chat_poll(request, session_id):\n"
    assert anchor in s
    view = '''@csrf_exempt
def page_ping(request):
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
        except:
            data = {}
        sid = data.get('session_id')
        page = (data.get('page') or '')[:500]
        if sid and page:
            upd = {'current_page': page}
            if request.user.is_authenticated:
                upd['customer_name'] = getattr(request.user, 'full_name', '') or request.user.email
                upd['email'] = request.user.email
                if getattr(request.user, 'phone', ''):
                    upd['phone'] = request.user.phone
            LiveChatSession.objects.filter(id=sid).update(**upd)
        return JsonResponse({'ok': True})
    return JsonResponse({'ok': False})

'''
    s = s.replace(anchor, view + anchor, 1)
open(p, 'w', encoding='utf-8').write(s)
print('views ok')

# ============ 2. URLS ============
p = 'chatbot/urls.py'
s = open(p, encoding='utf-8').read()
if 'page-ping' not in s:
    anchor = "    path('live-chat/poll/<int:session_id>/', views.live_chat_poll, name='live_chat_poll'),\n"
    assert anchor in s
    s = s.replace(anchor, anchor + "    path('live-chat/page-ping/', views.page_ping, name='page_ping'),\n", 1)
open(p, 'w', encoding='utf-8').write(s)
print('urls ok')

# ============ 3. BASE.HTML: heartbeat + send page with messages ============
p = 'templates/base.html'
s = open(p, encoding='utf-8').read()
s = s.replace("client_id: clientId})})", "client_id: clientId, page: window.location.pathname})})", 1)
if 'ncPagePing' not in s:
    anchor = '</script>\n<div id="loginModalTransparent"'
    assert anchor in s, 'base anchor not found'
    js = '''function ncPagePing(){
  var sid = localStorage.getItem('nc_chat_session');
  if(!sid) return;
  fetch('/chatbot/live-chat/page-ping/', {method:'POST', headers:{'Content-Type':'application/json','X-CSRFToken':getCookie('csrftoken')}, body: JSON.stringify({session_id: parseInt(sid), page: window.location.pathname})}).catch(function(){});
}
ncPagePing();
setInterval(ncPagePing, 5000);
'''
    s = s.replace(anchor, js + anchor, 1)
open(p, 'w', encoding='utf-8').write(s)
print('base ok')

# ============ 4. ADMIN: auto-update list without refresh ============
os.makedirs('chatbot/static/chatbot', exist_ok=True)
open('chatbot/static/chatbot/admin_live.js', 'w', encoding='utf-8').write('''document.addEventListener('DOMContentLoaded', function () {
  var table = document.getElementById('result_list');
  if (!table) return;
  setInterval(function () {
    if (document.hidden) return;
    var active = document.activeElement;
    if (active && (active.tagName === 'INPUT' || active.tagName === 'SELECT')) return;
    fetch(window.location.href, { credentials: 'same-origin' })
      .then(function (r) { return r.text(); })
      .then(function (html) {
        var doc = new DOMParser().parseFromString(html, 'text/html');
        var fresh = doc.getElementById('result_list');
        var current = document.getElementById('result_list');
        if (fresh && current) current.innerHTML = fresh.innerHTML;
      })
      .catch(function () {});
  }, 5000);
});
''')
p = 'chatbot/admin.py'
s = open(p, encoding='utf-8').read()
if 'admin_live.js' not in s:
    anchor = "    ordering = []\n"
    assert anchor in s
    s = s.replace(anchor, anchor + "\n    class Media:\n        js = ('chatbot/admin_live.js',)\n", 1)
open(p, 'w', encoding='utf-8').write(s)
print('admin ok')
