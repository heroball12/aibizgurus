"""Sales preparation, deliberately separate from lead activity/call counters."""
import uuid
from django.conf import settings
from django.db import models


class OpportunityBrief(models.Model):
    lead = models.ForeignKey('crm.Lead', on_delete=models.CASCADE, related_name='opportunity_briefs')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    sources = models.JSONField(default=list)
    analysis = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')


class ProspectPage(models.Model):
    lead = models.OneToOneField('crm.Lead', on_delete=models.CASCADE, related_name='prospect_page')
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    rep = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    draft = models.JSONField(default=dict)
    published = models.JSONField(default=dict)
    demo_share = models.ForeignKey('core.DemoShareLink', null=True, blank=True, on_delete=models.SET_NULL)
    revision = models.PositiveIntegerField(default=0)
    published_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)


class ProspectPageEvent(models.Model):
    page = models.ForeignKey(ProspectPage, on_delete=models.CASCADE, related_name='events')
    kind = models.CharField(max_length=20, choices=[('view', 'Page viewed'), ('demo', 'Demo opened'), ('assessment', 'Assessment clicked')])
    visitor = models.CharField(max_length=64)
    day = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['page', 'kind', 'visitor', 'day'], name='unique_prospect_daily_event')]


class SalesProposal(models.Model):
    lead = models.ForeignKey('crm.Lead', on_delete=models.CASCADE, related_name='sales_proposals')
    version = models.PositiveIntegerField()
    content = models.JSONField(default=dict)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    assessment_at = models.DateTimeField()
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['lead', 'version'], name='unique_lead_proposal_version')]
