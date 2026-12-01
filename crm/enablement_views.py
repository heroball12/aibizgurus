import uuid
from datetime import timedelta
from urllib.parse import urlencode
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Count
from django.http import Http404, HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST, require_http_methods
from audit.utils import log_activity
from core.demo_profiles import profiles, resolve_profile
from core.rate_limits import consume_budget, request_identity
from .enablement_forms import ProspectPageForm, ProposalForm, PROPOSAL_FIELDS
from .enablement_service import WorkspaceError, check_active, evidence, fingerprint, generate_brief, draft_scope
from .models import Lead, OpportunityBrief, ProspectPage, ProspectPageEvent, SalesProposal, SalesProfile
from .sales import assessment_url
from .views import employee_required, get_internal_lead_or_404, is_sales_manager


def audit(user, lead, action):
    log_activity(user=user, action='update', model_label='crm.SalesWorkspace', object_id=lead.pk, message=action, metadata={'feature': 'sales_workspace'})


def locked_lead(user, pk, active=True):
    lead = Lead.objects.select_for_update().get(pk=get_internal_lead_or_404(user, pk).pk)
    # Recheck scope after acquiring the lock (assignment may have changed).
    if not user.is_active or (not is_sales_manager(user) and lead.assigned_to_id != user.pk):
        raise PermissionDenied
    if active:
        check_active(lead)
    return lead


def record_id(value):
    if not isinstance(value, str) or not value.isascii() or not value.isdigit() or len(value) > 12:
        raise Http404
    return int(value)


def suggested_demo(industry):
    value = (industry or '').strip().casefold()
    for profile in profiles():
        names = [profile['industry'], *profile['covers']]
        if value and any(value == name.casefold() or value in name.casefold() for name in names):
            return profile['slug']
    return 'business-technology'


@employee_required
@never_cache
@require_http_methods(['GET', 'POST'])
def workspace(request, pk):
    lead = get_internal_lead_or_404(request.user, pk)
    if not request.user.is_active:
        raise PermissionDenied
    specialist = request.user.can_manage_pricing()
    page = ProspectPage.objects.filter(lead=lead).first()
    brief = lead.opportunity_briefs.order_by('-pk').first()
    latest = lead.sales_proposals.order_by('-version').first() if specialist else None
    default_demo = suggested_demo(lead.industry)
    page_form = ProspectPageForm(initial={**(page.draft if page else {
        'business': lead.business_name or lead.name, 'demo': default_demo,
        'introduction': 'Explore how an AI employee could support your team, answer customer questions and help organize the next step.',
        'opportunity': 'Where could your team use more time for customers?',
    }), 'revision': page.revision if page else 0})
    proposal_form = ProposalForm(initial={**(latest.content if latest else {}), 'base_version': latest.version if latest else 0, 'assessment_at': latest.assessment_at if latest else lead.appointment_at}) if specialist else None
    error = ''
    tab = request.POST.get('tab', request.GET.get('tab', 'brief'))
    if tab not in ('brief', 'page', 'proposal'):
        tab = 'brief'
    if request.method == 'POST':
        action = request.POST.get('action', '')
        if action in ('save_proposal', 'approve_proposal', 'draft_scope') and not specialist:
            raise PermissionDenied('Only authorized AI Specialists can prepare or approve proposals.')
        try:
            if action == 'generate_brief':
                check_active(lead)
                sources = evidence(lead, request.user)
                result = generate_brief(lead, request.user, sources)
                with transaction.atomic():
                    fresh = locked_lead(request.user, pk)
                    if fingerprint(evidence(fresh, request.user)) != fingerprint(sources):
                        raise WorkspaceError('This record changed during generation. Refresh and prepare a new brief.')
                    OpportunityBrief.objects.create(lead=fresh, created_by=request.user, sources=sources, analysis=result)
            elif action == 'review_brief':
                with transaction.atomic():
                    locked_lead(request.user, pk)
                    target = get_object_or_404(OpportunityBrief, pk=record_id(request.POST.get('brief_id')), lead=lead)
                    if target != lead.opportunity_briefs.order_by('-pk').first():
                        raise WorkspaceError('A newer brief exists. Review the latest version.')
                    target.reviewed_at, target.reviewed_by = timezone.now(), request.user
                    target.save(update_fields=['reviewed_at', 'reviewed_by'])
            elif action in ('save_page', 'publish_page'):
                page_form = ProspectPageForm(request.POST)
                if action == 'publish_page' and page_form.is_valid() and not page_form.cleaned_data['reviewed']:
                    page_form.add_error('reviewed', 'Review the preview and confirm the customer-facing copy before publishing.')
                if not page_form.is_valid():
                    raise WorkspaceError('Please correct the highlighted page fields.')
                with transaction.atomic():
                    locked_lead(request.user, pk)
                    current, _ = ProspectPage.objects.get_or_create(lead=lead, defaults={'rep': request.user})
                    if current.revision != page_form.cleaned_data['revision']:
                        raise WorkspaceError('This page changed in another tab. Refresh before saving.')
                    current.draft = {k: v for k, v in page_form.cleaned_data.items() if k not in ('revision', 'reviewed')}
                    current.revision += 1
                    if action == 'publish_page':
                        current.published, current.rep = dict(current.draft), request.user
                        current.published_at = timezone.now()
                        current.expires_at = timezone.now() + timedelta(days=current.draft['days'])
                        current.demo_share = None
                        if current.draft['demo'] == 'automotive':
                            from core.models import DemoExperience, DemoShareLink
                            from core.experience.access import salesperson
                            exp = DemoExperience.objects.filter(slug='automotive', published=True, public_access=True, current_revision__isnull=False).first()
                            if exp and salesperson(request.user):
                                current.demo_share = DemoShareLink.objects.create(experience=exp, rep=request.user)
                    current.save()
            elif action == 'revoke_page':
                # Revocation remains possible for archived/restricted leads.
                with transaction.atomic():
                    locked_lead(request.user, pk, active=False)
                    current = get_object_or_404(ProspectPage.objects.select_for_update(), lead=lead)
                    current.published = {}
                    current.published_at = current.expires_at = None
                    current.token = uuid.uuid4()  # Old links cannot revive on republish.
                    current.revision += 1
                    current.save()
            elif action == 'draft_scope':
                # Drafting needs no completed quote or attestation yet. Preserve
                # all entered values without rendering unrelated save errors.
                proposal_form = ProposalForm(initial=request.POST.dict())
                result = draft_scope(lead, request.user, brief, request.POST)
                with transaction.atomic():
                    fresh = locked_lead(request.user, pk)
                    if fingerprint(evidence(fresh, request.user)) != fingerprint(brief.sources):
                        raise WorkspaceError('The record changed during drafting. Review a refreshed brief first.')
                draft = request.POST.dict()
                draft.update(result)
                proposal_form = ProposalForm(initial=draft)
                messages.info(request, 'Guru drafted the operational sections below. Review and edit them, then save a version. Your custom pricing was not sent to AI.')
            elif action == 'save_proposal':
                proposal_form = ProposalForm(request.POST)
                if not proposal_form.is_valid():
                    raise WorkspaceError('Please correct the highlighted proposal fields.')
                with transaction.atomic():
                    locked_lead(request.user, pk)
                    current = lead.sales_proposals.order_by('-version').first()
                    version = current.version if current else 0
                    if version != proposal_form.cleaned_data['base_version']:
                        raise WorkspaceError('A newer proposal version exists. Refresh before saving your revision.')
                    content = {k: proposal_form.cleaned_data[k] for k in PROPOSAL_FIELDS}
                    content['business'] = lead.business_name or lead.name
                    SalesProposal.objects.create(lead=lead, version=version+1, content=content, created_by=request.user, assessment_at=proposal_form.cleaned_data['assessment_at'])
            elif action == 'approve_proposal':
                if request.POST.get('approved') != 'on':
                    raise WorkspaceError('Review the proposal and confirm approval first.')
                with transaction.atomic():
                    locked_lead(request.user, pk)
                    target = get_object_or_404(SalesProposal, pk=record_id(request.POST.get('proposal_id')), lead=lead)
                    if target != lead.sales_proposals.order_by('-version').first():
                        raise WorkspaceError('Only the latest proposal version can be approved.')
                    if not target.approved_at:
                        target.approved_at, target.approved_by = timezone.now(), request.user
                        target.save(update_fields=['approved_at', 'approved_by'])
            else:
                raise WorkspaceError('Choose an available workspace action.')
            audit(request.user, lead, action)
            if action != 'draft_scope':
                messages.success(request, {'publish_page': 'Demo page published. Copy its link to share it.', 'revoke_page': 'Share link revoked.', 'save_proposal': 'New proposal version saved for review.', 'approve_proposal': 'Proposal version approved.'}.get(action, 'Saved.'))
                return redirect(reverse('sales_workspace', args=[pk]) + '?' + urlencode({'tab': tab}))
        except WorkspaceError as exc:
            error = str(exc)
    counts = {r['kind']: r['total'] for r in page.events.values('kind').annotate(total=Count('pk'))} if page else {}
    share_url, publication_warning = '', ''
    if page and page.published:
        try:
            resolve_public(page.token)
            share_url = request.build_absolute_uri(reverse('prospect_page', args=[page.token]))
        except Http404:
            publication_warning = 'This link has expired or is unavailable because the lead or its representative changed. Review the record and republish when appropriate, or revoke the link.'
    return render(request, 'crm/sales_workspace.html', {
        'lead': lead, 'page': page, 'brief': brief, 'page_form': page_form, 'proposal_form': proposal_form,
        'specialist': specialist, 'proposal': latest, 'proposals': lead.sales_proposals.order_by('-version')[:20] if specialist else [],
        'share_url': share_url, 'publication_warning': publication_warning, 'counts': counts, 'error': error, 'tab': tab, 'context_sheet_url': '',
        'guru_url': reverse('concierge') + '?' + urlencode({'embed': 1, 'sales': 1, 'lead': lead.pk}),
    })


def resolve_public(token):
    if not isinstance(token, (str, uuid.UUID)) or len(str(token)) > 36:
        raise Http404
    try:
        page = get_object_or_404(ProspectPage.objects.select_related('lead', 'rep', 'demo_share'), token=token)
    except (ValueError, ValidationError):
        raise Http404 from None
    if not page.published or not page.expires_at or page.expires_at <= timezone.now() or not page.rep.is_active or not page.rep.is_employee_or_admin():
        raise Http404
    if not is_sales_manager(page.rep) and page.lead.assigned_to_id != page.rep_id:
        raise Http404
    try:
        check_active(page.lead)
    except PermissionDenied:
        raise Http404 from None
    return page


def public_headers(response):
    response['X-Robots-Tag'] = 'noindex, nofollow, noarchive'
    response['Referrer-Policy'] = 'no-referrer'
    response['Cache-Control'] = 'private, no-store'
    return response


def demo_url(page):
    from core.experience.access import share_token
    if page.demo_share_id:
        exp = page.demo_share.experience
        if exp.published and exp.public_access and exp.current_revision_id:
            return reverse('experience_home') + '?' + urlencode({'ref': share_token(page.demo_share)})
    return reverse('demo') + '?' + urlencode({'industry': page.published.get('demo', '')}) + '#employeePanel'


def page_context(page, preview=False):
    content = page.draft if preview else page.published
    profile = resolve_profile(content.get('demo', ''))
    sender = SalesProfile.objects.filter(user=page.rep).first()
    return {'content': content, 'page': page, 'preview': preview, 'profile': profile,
            'rep_name': sender.display_name if sender else 'AI Business Gurus',
            'guru_url': reverse('concierge') + '?' + urlencode({'embed': 1, 'prospect': page.token})}


@require_GET
@never_cache
@ensure_csrf_cookie
def prospect_page(request, token):
    return public_headers(render(request, 'crm/prospect_page.html', page_context(resolve_public(token))))


@employee_required
@require_GET
@never_cache
def preview_page(request, pk):
    lead = get_internal_lead_or_404(request.user, pk)
    page = get_object_or_404(ProspectPage, lead=lead)
    return public_headers(render(request, 'crm/prospect_page.html', page_context(page, True)))


@require_POST
@never_cache
def prospect_action(request, token, kind):
    page = resolve_public(token)
    if kind not in ('view', 'demo', 'assessment'):
        raise Http404
    staff = request.user.is_authenticated and request.user.is_employee_or_admin()
    if not staff and consume_budget('prospect-events', request_identity(request), limit=120, window=3600):
        if not request.session.session_key:
            request.session.create()
        visitor = salted_hmac('prospect-visitor', f'{page.pk}:{request.session.session_key}').hexdigest()
        ProspectPageEvent.objects.get_or_create(page=page, kind=kind, visitor=visitor, day=timezone.localdate())
    if kind == 'view':
        return public_headers(HttpResponse(status=204))
    return public_headers(HttpResponseRedirect(demo_url(page) if kind == 'demo' else assessment_url(page.lead, page.rep)))


@employee_required
@require_GET
@never_cache
def proposal_print(request, pk, version):
    if not request.user.can_manage_pricing():
        raise PermissionDenied
    lead = get_internal_lead_or_404(request.user, pk)
    proposal = get_object_or_404(SalesProposal, lead=lead, version=version)
    return public_headers(render(request, 'crm/proposal_print.html', {
        'proposal': proposal, 'lead': lead, 'sections': [(label, proposal.content.get(key, '')) for key, label in PROPOSAL_FIELDS.items()],
        'superseded': lead.sales_proposals.filter(version__gt=version).exists(),
    }))
