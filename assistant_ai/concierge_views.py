import hashlib
import json
import uuid
from datetime import timedelta

from django import forms
from django.conf import settings
from django.db import IntegrityError, transaction
from django.http import JsonResponse, Http404
from django.shortcuts import get_object_or_404, render
from django.templatetags.static import static
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST

from core.forms import ConsultationRequestForm
from core.rate_limits import consume_budget, request_identity
from crm.models import Lead
from . import concierge, demo_video, concierge_context, sales_concierge
from .models import ConciergeCall, ConciergeSubmission


def owner_digest(request):
    if not request.session.session_key:
        request.session.create()
    return hashlib.sha256(request.session.session_key.encode()).hexdigest()


def body(request):
    try:
        if len(request.body) > 12_000:
            return None
        value = json.loads(request.body)
        return value if isinstance(value, dict) else None
    except (ValueError, UnicodeDecodeError):
        return None


def error(message, status=400):
    return JsonResponse({"error": message}, status=status)


@require_GET
@never_cache
@ensure_csrf_cookie
def concierge_home(request):
    from crm.enablement_views import resolve_public
    from crm.sales import assessment_url
    from urllib.parse import urlsplit, parse_qs
    prospect = resolve_public(request.GET['prospect']) if request.GET.get('prospect') else None
    if prospect and any(request.GET.get(k) for k in ('proctor', 'sales', 'industry', 'handoff')):
        raise Http404('Choose one conversation mode.')
    from core.demo_profiles import resolve_profile, profiles
    from training import proctor
    training_session = proctor.owned_session(request, request.GET["proctor"]) if request.GET.get("proctor") else None
    if training_session and (request.GET.get("sales") or request.GET.get("industry") or request.GET.get("handoff")):
        raise Http404("Choose one conversation mode.")
    sales_guide = request.GET.get("sales") == "1"
    sales_lead = sales_concierge.selected_lead(request, request.GET.get("lead")) if sales_guide else None
    if sales_guide and ("industry" in request.GET or "handoff" in request.GET):
        raise Http404("Choose the sales coach or an industry demo.")
    demo_profile = resolve_profile(request.GET["industry"]) if "industry" in request.GET else None
    if "industry" in request.GET and not demo_profile:
        raise Http404("Demo category not found")
    available = demo_profile["slug"] in demo_video.available_profiles() if demo_profile else concierge.is_available()
    directory = concierge.pages()
    embedded = bool(training_session) or sales_guide or request.GET.get("embed") == "1"
    initial = request.GET.get("page", "home")
    if initial not in directory or not directory[initial]["embedded"]:
        initial = "home"
    owner_digest(request)
    transfer = concierge_context.handoff(request.session, request.GET.get("handoff"), demo_profile["slug"]) if demo_profile else None
    auto_start = bool(transfer and ConciergeCall.objects.filter(pk=transfer["source_call"], owner_digest=owner_digest(request), active=False, status="ended").exists())
    return render(request, "assistant_ai/concierge.html", {
        "config": {
            "prospectPage": str(prospect.token) if prospect else None,
            "prospectQuery": {"assessment": {"ref": parse_qs(urlsplit(assessment_url(prospect.lead, prospect.rep)).query)['ref'][0]}, "demo": {"industry": prospect.published['demo']}} if prospect else {},
            "available": available, "pages": directory, "initialPage": initial,
            "startUrl": reverse("concierge_start"), "followupUrl": reverse("concierge_followup"),
            "maxSeconds": settings.VIDEO_CONCIERGE_MAX_SECONDS,
            "proctor": str(training_session.pk) if training_session else None,
            "embedded": embedded, "salesGuide": sales_guide, "salesLead": sales_lead.pk if sales_lead else None,
            "employeeName": demo_profile["name"] if demo_profile else "Guru",
            "industry": demo_profile["slug"] if demo_profile else "",
            "demoDirectory": {p["slug"]: {"name": p["name"], "label": p["industry"]} for p in profiles()},
            "callModuleUrl": static("js/concierge-call.js"),
            "typingAudioUrl": static("audio/typing-status.mp3"),
            "handoff": {"id": transfer["id"], "mode": transfer["mode"], "autoStart": auto_start} if transfer else None,
        },
        "embedded": embedded, "sales_guide": sales_guide or bool(training_session), "training_proctor": bool(training_session),
        "available": available, "directory": directory,
        "demo_profile": demo_profile, "prospect_page": prospect,
        "handoff": transfer,
        "employee_name": demo_profile["name"] if demo_profile else "Guru",
        "portrait": demo_profile["portrait"] if demo_profile else static("img/guru-helmet.jpg"),
        "portrait_alt": demo_profile["portrait_alt"] if demo_profile else "Guru, a graphite robot with violet light and gold details",
        "initial_path": directory[initial]["path"], "initial_label": directory[initial]["label"],
        "followup_form": FollowupForm(),
    })


@require_GET
def concierge_terms(request):
    return render(request, "assistant_ai/concierge_terms.html")


@require_POST
@never_cache
def start_call(request):
    data = body(request)
    if not data:
        return error("Please agree to the AI Business Gurus Terms of Service before starting.")
    from crm.enablement_views import resolve_public
    from . import prospect_concierge
    prospect = resolve_public(data['prospectPage']) if data.get('prospectPage') else None
    if prospect and any(data.get(k) for k in ('proctor', 'salesGuide', 'industry', 'handoff')):
        return error('Choose one conversation mode.')
    from core.demo_profiles import resolve_profile
    from training import proctor
    training_session = proctor.owned_session(request, data["proctor"]) if data.get("proctor") else None
    if training_session and (data.get("salesGuide") or data.get("industry") or data.get("handoff")):
        return error("Choose one conversation mode.")
    sales_guide = data.get("salesGuide") is True
    if "salesGuide" in data and not isinstance(data["salesGuide"], bool):
        return error("Choose a valid conversation mode.")
    sales_lead = sales_concierge.selected_lead(request, data.get("salesLead")) if sales_guide else None
    if sales_guide and (data.get("industry") or data.get("handoff")):
        return error("Choose the sales coach or an industry demo.")
    demo_profile = None
    if data.get("industry"):
        if not isinstance(data["industry"], str):
            return error("Choose a valid demo category.")
        demo_profile = resolve_profile(data["industry"])
        if not demo_profile:
            return error("Choose a valid demo category.")
    transfer = concierge_context.handoff(request.session, data.get("handoff"), demo_profile["slug"]) if demo_profile else None
    if data.get("handoff") and not transfer:
        return error("This introduction has expired. Please start a new conversation.", 409)
    if not transfer and data.get("consent") is not True:
        return error("Please agree to the AI Business Gurus Terms of Service before starting.")
    if demo_profile:
        if demo_profile["slug"] not in demo_video.available_profiles():
            return error("This video employee is not connected yet. Please use the text demo.", 503)
    if not demo_profile and not concierge.is_available():
        return error("Live Guru coaching is unavailable. Continue with your lesson or saved practice in the Academy." if training_session else "Live video is not available yet. You can still browse services, schedule a consultation or request help below.", 503)
    owner = owner_digest(request)
    now = timezone.now()
    try:
        with transaction.atomic():
            ConciergeCall.objects.filter(owner_digest=owner, active=True, created_at__lt=now-timedelta(minutes=10)).update(active=False, status="expired")
            if ConciergeCall.objects.filter(owner_digest=owner, active=True).exists():
                existing = ConciergeCall.objects.get(owner_digest=owner, active=True)
                return JsonResponse({"error":"A video call is already open in this browser. Use End call to close it before starting another.", "existingCall":{"id":str(existing.pk),"stopUrl":reverse("concierge_stop",args=[existing.pk])}}, status=409)
            if not consume_budget("concierge-start", request_identity(request), limit=settings.VIDEO_CONCIERGE_HOURLY_LIMIT, window=3600):
                return error("The live coaching limit has been reached. Continue with your lesson or saved practice." if training_session else "You’ve reached the video call limit for now. You can still book or send a request.", 429)
            if not consume_budget("concierge-daily", "platform", limit=settings.VIDEO_CONCIERGE_DAILY_LIMIT, window=86400):
                return error("Live coaching is at capacity today. Continue with your lesson or saved practice." if training_session else "Live video is at capacity today. Please use the consultation calendar or send a request.", 429)
            # Atomically consume the source call's transfer permission. Only the
            # same visitor's explicitly consented, closed Guru call can grant it.
            if transfer and not ConciergeCall.objects.filter(pk=transfer["source_call"], owner_digest=owner, active=False, status="ended").update(status="transferred"):
                return error("Guru’s introduction has already been used or the call is still open. Please end it before starting a new conversation.", 409)
            call = ConciergeCall.objects.create(owner_digest=owner)
    except IntegrityError:
        return error("A video call is already being started. Please wait.", 409)
    try:
        if prospect:
            result = prospect_concierge.create_session(prospect, concierge_context.visitor(request.session))
        elif training_session:
            result = proctor.create_session(training_session)
        elif sales_guide:
            result = sales_concierge.create_session(sales_lead)
        elif demo_profile:
            result = demo_video.create_session(demo_profile, transfer["context"]) if transfer else demo_video.create_session(demo_profile)
        else:
            result = concierge.create_session(data.get("page", "home"), concierge_context.visitor(request.session))
        provider_id = uuid.UUID(str(result.get("id", "")))
    except (concierge.RunwayError, ValueError, AttributeError):
        call.status, call.active = "failed", False
        call.save(update_fields=["status", "active"])
        if transfer:
            ConciergeCall.objects.filter(pk=transfer["source_call"], owner_digest=owner, status="transferred").update(status="ended")
        return error("Guru could not connect. Try again or continue with your Academy practice." if training_session else "The live video connection could not start. Please try again or request a follow-up.", 502)
    call.provider_id, call.status = provider_id, "pending"
    call.save(update_fields=["provider_id", "status"])
    if not demo_profile and not sales_guide and not training_session:
        request.session["concierge_guru_call"] = str(call.id)
    return JsonResponse({"id": str(call.id), "status": "pending", "contextUrl": reverse("concierge_context", args=[call.id]) if not demo_profile and not sales_guide and not training_session else None, "textUrl":reverse("concierge_text",args=[call.id]), "pollUrl": reverse("concierge_poll", args=[call.id]), "stopUrl": reverse("concierge_stop", args=[call.id])}, status=201)


def owned_call(request, call_id):
    return get_object_or_404(ConciergeCall, id=call_id, owner_digest=owner_digest(request))


@require_POST
@never_cache
def save_context(request, call_id):
    call = owned_call(request, call_id)
    if not call.active or call.status != "issued" or request.session.get("concierge_guru_call") != str(call.id):
        return error("Reconnect with Guru before making an introduction.", 409)
    data = body(request)
    if data is None:
        return error("Invalid introduction.")
    try:
        details = concierge_context.clean_details(data)
    except ValueError as exc:
        return error(str(exc))
    if not consume_budget("concierge-context", str(call.id), limit=40, window=300):
        return error("Please finish this conversation before making more introductions.", 429)
    if "industry" in data:
        from core.demo_profiles import resolve_profile
        profile = resolve_profile(data["industry"]) if isinstance(data["industry"], str) else None
        if not profile:
            return error("Choose a valid demo category.")
        transfer = concierge_context.prepare(request.session, call.id, profile["slug"], details, data.get("mode"))
        return JsonResponse({"handoff": transfer["id"], "industry": profile["slug"]})
    concierge_context.remember(request.session, details)
    return JsonResponse({"remembered": True})


@require_POST
@never_cache
def poll_call(request, call_id):
    call = owned_call(request, call_id)
    if not call.active or call.status != "pending":
        return error("This call is no longer waiting to connect. Start a new call.", 409)
    if not consume_budget("concierge-poll", str(call.id), limit=70, window=300):
        return error("The video connection took too long. End this call and try again.", 429)
    try:
        result = concierge.runway_request("GET", f"/realtime_sessions/{call.provider_id}")
    except concierge.RunwayError as exc:
        return error(str(exc), 502)
    status = result.get("status")
    if status == "READY" and isinstance(result.get("sessionKey"), str) and result["sessionKey"]:
        # Only one caller can claim this session's short-lived connection key.
        claimed = ConciergeCall.objects.filter(pk=call.pk, active=True, status="pending").update(status="issued")
        if not claimed:
            return error("This call has already connected or ended.", 409)
        return JsonResponse({"status": "ready", "credentials": {"sessionId": str(call.provider_id), "sessionKey": result["sessionKey"]}})
    if status in {"FAILED", "CANCELED", "CANCELLED", "COMPLETED", "ENDED", "EXPIRED"}:
        ConciergeCall.objects.filter(pk=call.pk).update(status="ended", active=False)
        return error("The video session ended before connecting. Please try again.", 502)
    if timezone.now()-call.created_at > timedelta(seconds=120):
        return error("The video connection took too long. End this call and try again.", 504)
    return JsonResponse({"status": "pending"})


@require_POST
@never_cache
def stop_call(request, call_id):
    call = owned_call(request, call_id)
    if not call.active:
        return JsonResponse({"status": "ended"})
    ConciergeCall.objects.filter(pk=call.pk).update(status="ending")
    try:
        concierge.runway_request("DELETE", f"/realtime_sessions/{call.provider_id}")
    except concierge.RunwayError as exc:
        try:
            remote = concierge.runway_request("GET", f"/realtime_sessions/{call.provider_id}")
        except concierge.RunwayError:
            return error(str(exc), 502)
        if remote.get("status") not in {"COMPLETED", "FAILED", "CANCELED", "CANCELLED", "ENDED", "EXPIRED"}:
            return error(str(exc), 502)
    ConciergeCall.objects.filter(pk=call.pk).update(active=False, status="ended")
    return JsonResponse({"status": "ended"})


class FollowupForm(ConsultationRequestForm):
    message = forms.CharField(required=False, max_length=4000, label="Growth goal or support request", widget=forms.Textarea(attrs={"rows":4}))
    consent = forms.BooleanField(label="Send these details to AI Business Gurus so the team can contact me about this request.")
    website = forms.CharField(required=False, widget=forms.HiddenInput)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["message"].max_length = 4000
        self.fields["message"].widget.attrs["maxlength"] = 4000
        self.fields["message"].label = "Growth goal or support request"
        for field in self.fields.values():
            if getattr(field, "max_length", None):
                field.widget.attrs["maxlength"] = field.max_length


@require_POST
@never_cache
def submit_followup(request):
    form = FollowupForm(request.POST)
    if not form.is_valid() or request.POST.get("website"):
        return JsonResponse({"error": "Please check the form and confirm you want us to contact you.", "fields": form.errors.get_json_data()}, status=400)
    try:
        submission_id = uuid.UUID(request.POST.get("submission_id", ""))
    except ValueError:
        return error("Please refresh and try again.")
    owner = owner_digest(request)
    existing = ConciergeSubmission.objects.filter(pk=submission_id, owner_digest=owner).first()
    if existing:
        return JsonResponse({"sent": True, "reference": existing.consultation_id})
    try:
        with transaction.atomic():
            if not consume_budget("consultation", request_identity(request), limit=5, window=3600):
                return error("Too many requests. Please try again later or use the consultation calendar.", 429)
            obj = form.save()
            ConciergeSubmission.objects.create(id=submission_id, owner_digest=owner, consultation=obj)
            Lead.objects.create(lead_type="internal_sales", name=obj.name, email=obj.email, phone=obj.phone,
                business_name=obj.business_name, industry=obj.industry, source="Video concierge follow-up",
                status="new", notes=obj.message)
    except IntegrityError:
        existing = ConciergeSubmission.objects.filter(pk=submission_id, owner_digest=owner).first()
        if not existing:
            return error("Please refresh and try again.", 409)
        obj = existing.consultation
    return JsonResponse({"sent": True, "reference": obj.pk})


@require_POST
@never_cache
def text_input(request, call_id):
    """Turn typed input into speech for Runway's native voice-only Character."""
    from django.core import signing
    call = owned_call(request, call_id)
    if not call.active or call.status != "issued":
        return error("Start a live conversation before sending a message.", 409)
    data = body(request)
    text = data.get("message") if data else None
    if not isinstance(text, str) or not text.strip() or len(text) > 500:
        return error("Please enter a message of 500 characters or fewer.")
    if not consume_budget("concierge-text", str(call.id), limit=12, window=600):
        return error("This call has reached its typed message limit. You can use your mic or request a follow-up.", 429)
    if not consume_budget("concierge-text-daily", "platform", limit=settings.VIDEO_CONCIERGE_DAILY_LIMIT * 12, window=86400):
        return error("Typed conversations are at capacity. Please use your mic or request a follow-up.", 429)
    try:
        result = concierge.runway_request("POST", "/text_to_speech", {
            "model":"eleven_multilingual_v2", "promptText":text.strip(),
            "voice":{"type":"runway-preset", "presetId":"Maya"},
        })
        task_id = str(uuid.UUID(result["id"]))
    except (concierge.RunwayError, KeyError, ValueError, TypeError):
        return error("Your message could not be prepared. Please try again or use your microphone.", 502)
    token = signing.dumps({"call":str(call.pk), "task":task_id}, salt="concierge-typed-input")
    return JsonResponse({"token":token, "pollUrl":reverse("concierge_text_status",args=[call.pk])}, status=201)


@require_POST
@never_cache
def text_status(request, call_id):
    from django.core import signing
    from django.http import HttpResponse
    call = owned_call(request, call_id)
    if not call.active or call.status != "issued":
        return error("This video conversation has ended.", 409)
    data = body(request)
    try:
        task = signing.loads(data.get("token", "") if data else "", salt="concierge-typed-input", max_age=120)
        if task["call"] != str(call.pk):
            raise ValueError
        task_id = str(uuid.UUID(task["task"]))
    except (signing.BadSignature, ValueError, KeyError, TypeError):
        return error("That message has expired. Please send it again.", 400)
    if not consume_budget("concierge-text-poll", task_id, limit=45, window=300):
        return error("That message took too long. Please try again.", 429)
    try:
        result = concierge.runway_request("GET", "/tasks/"+task_id)
        if result.get("status") == "SUCCEEDED":
            output = result.get("output", [])
            if not isinstance(output, list) or not output or not isinstance(output[0],str):
                raise concierge.RunwayError
            audio = concierge.fetch_speech_audio(output[0])
            return HttpResponse(audio, content_type="audio/mpeg")
        if result.get("status") in {"FAILED", "CANCELED", "CANCELLED"}:
            raise concierge.RunwayError
    except concierge.RunwayError:
        return error("Your message could not be delivered. Please try again or use your microphone.", 502)
    return JsonResponse({"status":"pending"}, status=202)
