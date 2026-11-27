# chatbot/middleware.py - NEW FILE
from django.utils import timezone
from datetime import timedelta

class LiveVisitorMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Don't track admin ajax, static, chatbot polling - only real pages
        path = request.path
        if not path.startswith('/static/') and not path.startswith('/media/') and '/chatbot/live-chat/poll' not in path and '/chatbot/agent-check' not in path:
            try:
                if not request.session.session_key:
                    request.session.create()
                from .models import LiveVisitor
                # Delete old visitors > 2 mins ago
                LiveVisitor.objects.filter(last_seen__lt=timezone.now() - timedelta(minutes=2)).delete()
                LiveVisitor.objects.update_or_create(
                    session_key=request.session.session_key,
                    defaults={
                        'ip': request.META.get('REMOTE_ADDR', ''),
                        'page': path + ('?' + request.META.get('QUERY_STRING', '') if request.META.get('QUERY_STRING') else ''),
                        'user_agent': request.META.get('HTTP_USER_AGENT', '')[:500],
                        'is_staff': request.user.is_staff if request.user.is_authenticated else False,
                        'last_seen': timezone.now(),
                    }
                )
            except Exception as e:
                print(f"Visitor track error: {e}")
        response = self.get_response(request)
        return response