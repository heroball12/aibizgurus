import copy
import json
import uuid
from datetime import timedelta
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from django.contrib.auth import get_user_model
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from core.models import DemoExperience, DemoRevision
from crm.models import Lead, LeadActivity, LeadNote, OpportunityBrief, ProspectPage, ProspectPageEvent, SalesProposal
from crm.enablement_forms import PROPOSAL_FIELDS
from crm.enablement_service import evidence, generate_brief, draft_scope, WorkspaceError
from assistant_ai import prospect_concierge
from crm.email_generator.context import links_for
from crm.enablement_views import suggested_demo


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend', PUBLIC_BASE_URL='https://aibiz.guru')
class EnablementTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.rep = User.objects.create_user(username='enablement-rep', role='employee')
        self.other = User.objects.create_user(username='enablement-other', role='employee')
        self.owner = User.objects.create_user(username='enablement-owner', role='owner')
        self.lead = Lead.objects.create(business_name='Example Motors', industry='Automotive', assigned_to=self.rep, notes='The team wants to discuss after-hours intake.')
        self.client.force_login(self.rep)
        self.url = reverse('sales_workspace', args=[self.lead.pk])
        self.page_data = {'action': 'publish_page', 'tab': 'page', 'revision': 0, 'business': 'Example Motors', 'headline': 'Meet your next AI employee.', 'introduction': 'Explore how AI could support your customer intake.', 'opportunity': 'What happens to an inquiry after hours?', 'demo': 'automotive', 'days': 30, 'reviewed': 'on'}
        self.analysis = {'opportunities': [{'title': 'After-hours intake', 'hypothesis': 'An AI employee could help capture after-hours inquiries.', 'question': 'How does your team handle those inquiries today?', 'first_step': 'Review the intake workflow during a Growth Assessment.', 'source_ids': ['S1']}], 'unknowns': ['Current inquiry volume is unconfirmed.']}

    def publish(self):
        self.assertEqual(self.client.post(self.url, self.page_data).status_code, 302)
        return ProspectPage.objects.get(lead=self.lead)

    def specialist(self):
        self.rep.is_ai_specialist = True
        self.rep.save(update_fields=['is_ai_specialist'])

    def proposal_data(self):
        return {**{key: f'Reviewed assessment information for {key}.' for key in PROPOSAL_FIELDS}, 'custom_pricing': 'Custom build: $8,500 as discussed in the assessment.', 'action': 'save_proposal', 'tab': 'proposal', 'base_version': 0, 'assessment_confirmed': 'on', 'assessment_at': (timezone.now()-timedelta(hours=2)).isoformat()}

    def reviewed_brief(self):
        return OpportunityBrief.objects.create(lead=self.lead, created_by=self.rep, sources=evidence(self.lead, self.rep), analysis=self.analysis, reviewed_at=timezone.now(), reviewed_by=self.rep)

    def test_workspace_access_and_no_write_on_get(self):
        for tab in ('brief', 'page', 'proposal'):
            self.assertEqual(self.client.get(self.url, {'tab': tab}).status_code, 200)
        self.assertEqual(ProspectPage.objects.count(), 0)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_public_snapshot_is_explicit_and_private_notes_stay_private(self):
        self.lead.notes = 'PRIVATE_SENTINEL personnel details'
        self.lead.notes_sensitive = True
        self.lead.assessment_brief = {'pricing': 'PRICE_SENTINEL $500', 'workflow': 'INTERNAL_WORKFLOW_SENTINEL'}
        self.lead.save()
        page = self.publish()
        response = Client().get(reverse('prospect_page', args=[page.token]))
        self.assertContains(response, 'Example Motors')
        for secret in ('PRIVATE_SENTINEL', 'PRICE_SENTINEL', 'INTERNAL_WORKFLOW_SENTINEL', 'zoominfo', 'widget-team'):
            self.assertNotContains(response, secret)
        self.assertEqual(response['Referrer-Policy'], 'no-referrer')
        self.assertIn('no-store', response['Cache-Control'])
        self.assertIn('noindex', response['X-Robots-Tag'])
        self.client.post(self.url, {**self.page_data, 'action': 'save_page', 'revision': 1, 'headline': 'Unpublished change'})
        self.assertNotContains(Client().get(reverse('prospect_page', args=[page.token])), 'Unpublished change')
        self.assertContains(self.client.get(reverse('sales_page_preview', args=[self.lead.pk])), 'Unpublished change')

    def test_review_and_optimistic_revision_are_required(self):
        response = self.client.post(self.url, {**self.page_data, 'reviewed': ''})
        self.assertContains(response, 'Review the preview')
        self.assertFalse(ProspectPage.objects.exists())
        self.publish()
        self.assertContains(self.client.post(self.url, self.page_data), 'changed in another tab')
        self.assertEqual(ProspectPage.objects.get(lead=self.lead).revision, 1)

    def test_public_copy_blocks_pricing_guarantees_and_sensitive_text(self):
        for text in ('Only $500 monthly', 'Guaranteed results', 'Confidential customer records'):
            self.assertContains(self.client.post(self.url, {**self.page_data, 'introduction': text}), 'Remove pricing')
        self.assertFalse(ProspectPage.objects.exists())

    def test_revoke_rotates_link_and_republish_does_not_restore_old_token(self):
        page = self.publish()
        original = reverse('prospect_page', args=[page.token])
        self.client.post(self.url, {'action': 'revoke_page', 'tab': 'page'})
        self.assertEqual(Client().get(original).status_code, 404)
        self.client.post(self.url, {**self.page_data, 'revision': 2})
        page.refresh_from_db()
        self.assertEqual(Client().get(original).status_code, 404)
        self.assertEqual(Client().get(reverse('prospect_page', args=[page.token])).status_code, 200)

    def test_expiry_reassignment_and_inactive_rep_disable_links(self):
        page = self.publish()
        url = reverse('prospect_page', args=[page.token])
        page.expires_at = timezone.now()-timedelta(seconds=1)
        page.save()
        self.assertEqual(Client().get(url).status_code, 404)
        page.expires_at = timezone.now()+timedelta(days=1)
        page.save()
        self.lead.assigned_to = self.other
        self.lead.save()
        self.assertEqual(Client().get(url).status_code, 404)
        self.lead.assigned_to = self.rep
        self.lead.save()
        self.rep.is_active = False
        self.rep.save()
        self.assertEqual(Client().get(url).status_code, 404)

    def test_closed_leads_cannot_publish_generate_or_keep_shared_pages(self):
        page = self.publish()
        self.lead.status = 'do_not_contact'
        self.lead.save()
        self.assertEqual(Client().get(reverse('prospect_page', args=[page.token])).status_code, 404)
        self.assertEqual(self.client.post(self.url, {**self.page_data, 'revision': 1}).status_code, 403)
        with patch('crm.enablement_service.PlatformAIService.structured_json') as ai:
            self.assertEqual(self.client.post(self.url, {'action': 'generate_brief'}).status_code, 403)
            ai.assert_not_called()
        self.assertEqual(self.client.post(self.url, {'action': 'revoke_page'}).status_code, 302)

    def test_engagement_is_daily_anonymous_deduped_and_never_a_call(self):
        page = self.publish()
        before = LeadActivity.objects.count()
        guest = Client()
        view = reverse('prospect_action', args=[page.token, 'view'])
        self.assertEqual(guest.get(view).status_code, 405)
        for _ in range(3):
            self.assertEqual(guest.post(view).status_code, 204)
        self.client.post(view)
        self.assertEqual(ProspectPageEvent.objects.count(), 1)
        self.assertEqual(LeadActivity.objects.count(), before)
        self.assertEqual(guest.post(reverse('prospect_action', args=[page.token, 'unknown'])).status_code, 404)

    def test_booking_attribution_is_retained_and_click_is_not_booking(self):
        page = self.publish()
        response = Client().post(reverse('prospect_action', args=[page.token, 'assessment']))
        token = parse_qs(urlsplit(response.url).query)['ref'][0]
        self.assertEqual(signing.loads(token, salt='assessment-attribution'), {'lead': self.lead.pk, 'rep': self.rep.pk})
        self.lead.refresh_from_db()
        self.assertIsNone(self.lead.appointment_at)

    def test_automotive_reuses_full_dealership_with_rep_attribution(self):
        experience = DemoExperience.objects.create(slug='automotive', name='Automotive', published=True)
        revision = DemoRevision.objects.create(experience=experience, version='test', content={})
        experience.current_revision = revision
        experience.save()
        page = self.publish()
        response = Client().post(reverse('prospect_action', args=[page.token, 'demo']))
        self.assertTrue(response.url.startswith(reverse('experience_home')+'?ref='))
        self.assertEqual(page.demo_share.rep, self.rep)

    def test_csrf_is_required_for_public_events_and_staff_edits(self):
        page = self.publish()
        guest = Client(enforce_csrf_checks=True)
        self.assertEqual(guest.post(reverse('prospect_action', args=[page.token, 'view'])).status_code, 403)
        guest.force_login(self.rep)
        self.assertEqual(guest.post(self.url, self.page_data).status_code, 403)

    def test_brief_uses_bounded_nonsensitive_sources_and_rejects_fake_citations(self):
        self.lead.notes_sensitive = True
        self.lead.notes = 'NEVER_SEND_THIS'
        self.lead.assessment_brief = {'pricing': '$9,000', 'workflow': 'Manual intake'}
        self.lead.save()
        LeadNote.objects.create(lead=self.lead, user=self.rep, note='SECRET_STAFF_NOTE', is_sensitive=True)
        sources = evidence(self.lead, self.rep)
        serialized = json.dumps(sources)
        self.assertNotIn('NEVER_SEND_THIS', serialized)
        self.assertNotIn('SECRET_STAFF_NOTE', serialized)
        self.assertNotIn('$9,000', serialized)
        self.assertIn('Manual intake', serialized)
        with patch('crm.enablement_service.PlatformAIService.structured_json', return_value=(self.analysis, {'status': 'success'})):
            self.assertEqual(self.client.post(self.url, {'action': 'generate_brief'}).status_code, 302)
        broken = copy.deepcopy(self.analysis)
        broken['opportunities'][0]['source_ids'] = ['INVENTED']
        with patch('crm.enablement_service.PlatformAIService.structured_json', return_value=(broken, {'status': 'success'})):
            self.assertContains(self.client.post(self.url, {'action': 'generate_brief'}), 'unsupported references')
        self.assertEqual(OpportunityBrief.objects.count(), 1)

    def test_provider_failure_does_not_fabricate_a_brief(self):
        with patch('crm.enablement_service.PlatformAIService.structured_json', return_value=({}, {'status': 'error', 'category': 'permission'})):
            self.assertContains(self.client.post(self.url, {'action': 'generate_brief'}), 'denied access')
        self.assertFalse(OpportunityBrief.objects.exists())

    def test_no_evidence_does_not_call_provider(self):
        with patch('crm.enablement_service.PlatformAIService.structured_json') as ai:
            with self.assertRaises(WorkspaceError):
                generate_brief(self.lead, self.rep, [])
            ai.assert_not_called()

    def test_reassignment_during_generation_discards_output(self):
        def changed(**kwargs):
            Lead.objects.filter(pk=self.lead.pk).update(assigned_to=self.other)
            return self.analysis, {'status': 'success'}
        with patch('crm.enablement_service.PlatformAIService.structured_json', side_effect=changed):
            self.assertEqual(self.client.post(self.url, {'action': 'generate_brief'}).status_code, 404)
        self.assertFalse(OpportunityBrief.objects.exists())

    def test_only_specialists_access_proposal_content(self):
        for action in ('save_proposal', 'approve_proposal', 'draft_scope'):
            self.assertEqual(self.client.post(self.url, {**self.proposal_data(), 'action': action}).status_code, 403)
        self.specialist()
        self.assertEqual(self.client.post(self.url, self.proposal_data()).status_code, 302)
        proposal = SalesProposal.objects.get(lead=self.lead)
        self.rep.is_ai_specialist = False
        self.rep.save()
        self.assertNotContains(self.client.get(self.url, {'tab': 'proposal'}), '$8,500')
        self.assertEqual(self.client.get(reverse('sales_proposal_print', args=[self.lead.pk, proposal.version])).status_code, 403)

    def test_proposal_needs_actual_assessment_and_is_versioned_approved_separately(self):
        self.specialist()
        data = self.proposal_data()
        self.assertContains(self.client.post(self.url, {**data, 'assessment_confirmed': ''}), 'This field is required')
        self.assertContains(self.client.post(self.url, {**data, 'assessment_at': (timezone.now()+timedelta(days=1)).isoformat()}), 'has taken place')
        self.assertFalse(SalesProposal.objects.exists())
        self.assertEqual(self.client.post(self.url, data).status_code, 302)
        v1 = SalesProposal.objects.get(lead=self.lead)
        self.assertIsNone(v1.approved_at)
        approve = {'action': 'approve_proposal', 'proposal_id': v1.pk, 'approved': 'on', 'tab': 'proposal'}
        self.assertEqual(self.client.post(self.url, approve).status_code, 302)
        self.assertEqual(self.client.post(self.url, approve).status_code, 302)
        v1.refresh_from_db()
        self.assertIsNotNone(v1.approved_at)
        self.assertContains(self.client.post(self.url, data), 'newer proposal version')
        self.client.post(self.url, {**data, 'base_version': 1, 'recommended_build': 'New scope version'})
        self.assertContains(self.client.post(self.url, approve), 'Only the latest')
        self.assertContains(self.client.get(reverse('sales_proposal_print', args=[self.lead.pk, 1])), 'SUPERSEDED VERSION')
        self.assertNotEqual(v1.content['recommended_build'], SalesProposal.objects.get(lead=self.lead, version=2).content['recommended_build'])

    def test_scope_ai_excludes_pricing_and_only_returns_unsaved_operational_draft(self):
        self.specialist()
        brief = self.reviewed_brief()
        output = {key: 'Proposed operational scope to confirm during discovery.' for key in PROPOSAL_FIELDS if key != 'custom_pricing'}
        with patch('crm.enablement_service.PlatformAIService.structured_json', return_value=(output, {'status': 'success'})) as ai:
            response = self.client.post(self.url, {**self.proposal_data(), 'action': 'draft_scope'})
        self.assertContains(response, 'Guru drafted the operational sections')
        self.assertNotIn('$8,500', json.dumps(ai.call_args.kwargs))
        self.assertContains(response, '$8,500')
        self.assertFalse(SalesProposal.objects.exists())
        brief.reviewed_at = None
        brief.save()
        with self.assertRaises(WorkspaceError):
            draft_scope(self.lead, self.rep, brief, {})

    def test_guru_reuses_avatar_and_sees_only_published_copy(self):
        page = self.publish()
        self.lead.notes = 'CRM_SECRET_SENTINEL'
        self.lead.save()
        page.draft['headline'] = 'UNPUBLISHED_SENTINEL'
        page.save()
        with override_settings(RUNWAY_AVATAR_ID='existing-guru-avatar'):
            with patch('assistant_ai.concierge.runway_request', return_value={}) as runway:
                prospect_concierge.create_session(page)
        payload = runway.call_args.args[2]
        self.assertEqual(payload['avatar']['avatarId'], 'existing-guru-avatar')
        self.assertNotIn('CRM_SECRET_SENTINEL', json.dumps(payload))
        self.assertNotIn('UNPUBLISHED_SENTINEL', json.dumps(payload))
        self.assertIn('Example Motors', payload['personality'])
        self.assertNotIn('voice', payload)
        with patch('assistant_ai.concierge.runway_request', return_value={}) as returning:
            prospect_concierge.create_session(page, {'visitor_name': 'Alex'})
        self.assertIn('Welcome back, Alex', returning.call_args.args[2]['startScript'])

    @override_settings(VIDEO_CONCIERGE_ENABLED=True, RUNWAYML_API_SECRET='test-only', RUNWAY_AVATAR_ID='test-avatar', VIDEO_CONCIERGE_HOURLY_LIMIT=20, VIDEO_CONCIERGE_DAILY_LIMIT=100)
    def test_personalized_concierge_validates_mode_and_link_on_start(self):
        page = self.publish()
        guest = Client()
        self.assertEqual(guest.get(reverse('concierge'), {'prospect': page.token, 'sales': 1}).status_code, 404)
        self.assertEqual(guest.get(reverse('concierge'), {'prospect': page.token, 'embed': 1}).status_code, 200)
        payload = {'consent': True, 'prospectPage': str(page.token)}
        with patch('assistant_ai.prospect_concierge.create_session', return_value={'id': str(uuid.uuid4())}) as create:
            self.assertEqual(guest.post(reverse('concierge_start'), json.dumps({**payload, 'industry': 'automotive'}), content_type='application/json').status_code, 400)
            create.assert_not_called()
            self.assertEqual(guest.post(reverse('concierge_start'), json.dumps(payload), content_type='application/json').status_code, 201)
            create.assert_called_once()
        self.client.post(self.url, {'action': 'revoke_page'})
        self.assertEqual(Client().post(reverse('concierge_start'), json.dumps(payload), content_type='application/json').status_code, 404)

    def test_malformed_record_ids_do_not_raise_server_errors(self):
        self.specialist()
        for action, field in [('review_brief', 'brief_id'), ('approve_proposal', 'proposal_id')]:
            self.assertEqual(self.client.post(self.url, {'action': action, field: 'bad', 'approved': 'on'}).status_code, 404)

    def test_email_generator_uses_only_current_published_demo_link(self):
        page = self.publish()
        options = {'include_demo': True, 'include_assessment': False}
        self.assertEqual(links_for(self.lead, {}, options)['demo'], 'https://aibiz.guru'+reverse('prospect_page', args=[page.token]))
        page.expires_at = timezone.now()-timedelta(seconds=1)
        page.save()
        self.assertNotIn('/for/', links_for(self.lead, {}, options)['demo'])
        self.assertContains(self.client.get(self.url, {'tab': 'page'}), 'This link has expired')
        self.assertNotContains(self.client.get(self.url, {'tab': 'page'}), 'Ready to share.')

    def test_detailed_industries_choose_relevant_demos(self):
        self.assertEqual(suggested_demo('Car Dealership'), 'automotive')
        self.assertEqual(suggested_demo('Restaurant'), 'food-hospitality')
        self.assertEqual(suggested_demo('Insurance Agency'), 'professional-services')
        self.assertEqual(suggested_demo(''), 'business-technology')

    def test_source_change_during_generation_prevents_stale_brief(self):
        def changed(**kwargs):
            Lead.objects.filter(pk=self.lead.pk).update(notes='New discovery changes the context.')
            return self.analysis, {'status': 'success'}
        with patch('crm.enablement_service.PlatformAIService.structured_json', side_effect=changed):
            self.assertContains(self.client.post(self.url, {'action': 'generate_brief'}), 'changed during generation')
        self.assertFalse(OpportunityBrief.objects.exists())

    def test_scope_ai_rejects_pricing_and_keeps_user_form_on_failure(self):
        self.specialist()
        self.reviewed_brief()
        output = {key: 'Proposed operational scope to confirm.' for key in PROPOSAL_FIELDS if key != 'custom_pricing'}
        output['timeline'] = 'Only $500 per month.'
        with patch('crm.enablement_service.PlatformAIService.structured_json', return_value=(output, {'status': 'success'})):
            response = self.client.post(self.url, {**self.proposal_data(), 'action': 'draft_scope'})
        self.assertContains(response, 'restricted scope wording')
        self.assertContains(response, '$8,500')
        self.assertNotContains(response, 'This field is required')
        self.assertFalse(SalesProposal.objects.exists())

    def test_invalid_prospect_token_types_are_rejected(self):
        for value in ({'token': 'x'}, ['x'], 15, 'x'*100):
            self.assertEqual(Client().post(reverse('concierge_start'), json.dumps({'consent': True, 'prospectPage': value}), content_type='application/json').status_code, 404)
