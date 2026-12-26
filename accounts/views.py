import json
import secrets
from django.conf import settings
from django.contrib.auth import get_user_model, login
from django.contrib.auth.hashers import make_password
from django.contrib.auth.decorators import login_required
from django.core.mail import EmailMultiAlternatives
from django.core.validators import validate_email
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.template.loader import render_to_string
from django.utils.crypto import constant_time_compare
from django.views.decorators.http import require_POST
from .models import EmailOTP
from store.models import Order, Coupon
from store.views import get_more_to_love
User = get_user_model()

def home(request):
    return render(request, "home.html")

def detect_country_from_phone(phone):
    phone = (phone or "").replace(" ", "").replace("-", "").strip()
    mapping = {
        "+234": ("NG", "NGN"),
        "+233": ("GH", "GHS"),
        "+254": ("KE", "KES"),
        "+971": ("AE", "AED"),
        "+44": ("GB", "GBP"),
        "+27": ("ZA", "ZAR"),
        "+91": ("IN", "INR"),
        "+1": ("US", "USD"),
    }
    for prefix in sorted(mapping, key=len, reverse=True):
        if phone.startswith(prefix):
            return mapping[prefix]
    return "NG", "NGN"

def send_otp_view(request):
    if request.method == "GET":
        return render(request, "account/send_otp.html")
    email = (request.POST.get("email") or "").strip().lower()
    name = (request.POST.get("name") or "").strip()
    password = request.POST.get("password") or ""
    phone = (request.POST.get("phone") or "").strip()
    try:
        validate_email(email)
    except Exception:
        return render(request, "account/send_otp.html", {"error": "Please enter a valid email address."}, status=400)
    if not name or not password:
        return render(request, "account/send_otp.html", {"error": "Name and password are required."}, status=400)
    if User.objects.filter(email=email).exists():
        return render(request, "account/send_otp.html", {
            "error": "An account already exists with this email address. Please log in instead.",
            "account_exists": True,
            "email": email,
        }, status=400)
    request.session["otp_name"] = name
    request.session["otp_email"] = email
    request.session["otp_password_hash"] = make_password(password)
    request.session["otp_phone"] = phone
    EmailOTP.objects.filter(email=email, is_used=False).delete()
    code = f"{secrets.randbelow(900000) + 100000:06d}"
    EmailOTP.objects.create(email=email, code=code)
    try:
        html_content = render_to_string("emails/otp_email.html", {
            "name": name,
            "otp": code,
            "site_url": request.build_absolute_uri("/").rstrip("/"),
        })
        text_content = f"Hello {name},\n\nYour verification code is: {code}\n\nIt expires in 5 minutes. Do not share it with anyone.\n\n- NaturesCure Supplements Support Team"
        msg = EmailMultiAlternatives(
            "🌿 Your NaturesCure Supplements OTP Code - Verify Now",
            text_content,
            settings.DEFAULT_FROM_EMAIL,
            [email],
        )
        msg.attach_alternative(html_content, "text/html")
        try:
            import os
            from django.contrib.staticfiles import finders
            from email.mime.image import MIMEImage
            logo_path = finders.find("Natures-cure-logo.jpg")
            if logo_path and os.path.exists(logo_path):
                with open(logo_path, "rb") as f:
                    logo_img = MIMEImage(f.read())
                    logo_img.add_header("Content-ID", "<naturescure_logo>")
                    logo_img.add_header("Content-Disposition", "inline", filename="logo.jpg")
                    msg.attach(logo_img)
        except Exception:
            pass
        msg.send(fail_silently=False)
    except Exception:
        for key in ("otp_name", "otp_email", "otp_password_hash", "otp_phone"):
            request.session.pop(key, None)
        EmailOTP.objects.filter(email=email, code=code).delete()
        return render(request, "account/send_otp.html", {"error": "We could not send the verification email. Please try again."}, status=503)
    return redirect("verify_otp")

def verify_otp_view(request):
    email = request.session.get("otp_email")
    if not email:
        return redirect("send_otp")
    if request.method == "POST":
        entered_code = (request.POST.get("code") or "").strip()
        otp_record = EmailOTP.objects.filter(email=email, is_used=False).order_by("-created_at").first()
        if otp_record and not otp_record.is_expired() and not constant_time_compare(otp_record.code, entered_code):
            otp_record.attempts += 1
            otp_record.save(update_fields=["attempts"])
        otp = EmailOTP.objects.filter(email=email, code=entered_code, is_used=False).order_by("-created_at").first()
        if otp and otp.attempts < 5 and not otp.is_expired() and constant_time_compare(otp.code, entered_code):
            otp.is_used = True
            otp.save(update_fields=["is_used"])
            name = request.session.get("otp_name", "")
            password_hash = request.session.get("otp_password_hash")
            phone = request.session.get("otp_phone", "")
            country_code, currency = detect_country_from_phone(phone)
            user, created = User.objects.get_or_create(
                email=email,
                defaults={
                    "full_name": name,
                    "phone": phone,
                    "country_code": country_code,
                    "currency": currency,
                    "password": password_hash or "",
                },
            )
            if not created and phone:
                user.phone = phone
                user.country_code = country_code
                user.currency = currency
                user.save(update_fields=["phone", "country_code", "currency"])
            login(request, user, backend="django.contrib.auth.backends.ModelBackend")
            for key in ("otp_name", "otp_email", "otp_password_hash", "otp_phone"):
                request.session.pop(key, None)
            return redirect("dashboard")
        return render(request, "account/verify_otp.html", {
            "error": "The code is incorrect or has expired. Please try again.",
            "email": email,
        }, status=400)
    return render(request, "account/verify_otp.html", {"email": email})

@require_POST
def resend_otp_view(request):
    email = request.session.get("otp_email")
    name = request.session.get("otp_name", "")

    if not email:
        # Session has expired - redirect back to signup
        return redirect("send_otp")

    # Delete old unused OTPs, create a new one
    EmailOTP.objects.filter(email=email, is_used=False).delete()
    code = f"{secrets.randbelow(900000) + 100000:06d}"
    EmailOTP.objects.create(email=email, code=code)

    try:
        html_content = render_to_string("emails/otp_email.html", {
            "name": name,
            "otp": code,
            "site_url": request.build_absolute_uri("/").rstrip("/"),
        })
        text_content = f"Hello {name},\n\nYour new verification code is: {code}\n\nIt expires in 5 minutes. Do not share it with anyone.\n\n- NaturesCure Supplements Support Team"
        msg = EmailMultiAlternatives(
            "🌿 Your NaturesCure Supplements OTP Code - Verify Now",
            text_content,
            settings.DEFAULT_FROM_EMAIL,
            [email],
        )
        msg.attach_alternative(html_content, "text/html")
        try:
            import os
            from django.contrib.staticfiles import finders
            from email.mime.image import MIMEImage
            logo_path = finders.find("Natures-cure-logo.jpg")
            if logo_path and os.path.exists(logo_path):
                with open(logo_path, "rb") as f:
                    logo_img = MIMEImage(f.read())
                    logo_img.add_header("Content-ID", "<naturescure_logo>")
                    logo_img.add_header("Content-Disposition", "inline", filename="logo.jpg")
                    msg.attach(logo_img)
        except Exception:
            pass
        msg.send(fail_silently=False)
    except Exception:
        EmailOTP.objects.filter(email=email, code=code).delete()
        return render(request, "account/verify_otp.html", {
            "error": "We could not resend the code. Please try again.",
            "email": email,
        }, status=503)

    return render(request, "account/verify_otp.html", {
        "email": email,
        "success": "A new OTP has been sent to your email. Please check your inbox.",
    })

@require_POST
def set_preference(request):
    try:
        data = json.loads(request.body.decode("utf-8")) if request.body else {}
        country = str(data.get("country_code", "NG")).upper()
        currency = str(data.get("currency", "NGN")).upper()
        language = str(data.get("language", "EN")).upper()
        if len(country) > 5 or len(currency) > 5 or len(language) > 10:
            return JsonResponse({"ok": False, "error": "Invalid preference value."}, status=400)
        request.session["country_code"] = country
        request.session["currency"] = currency
        request.session["language"] = language
        if request.user.is_authenticated:
            request.user.country_code = country
            request.user.currency = currency
            request.user.save(update_fields=["country_code", "currency"])
        return JsonResponse({"ok": True})
    except (json.JSONDecodeError, UnicodeDecodeError, TypeError, ValueError):
        return JsonResponse({"ok": False, "error": "Invalid request data."}, status=400)