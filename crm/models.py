import uuid

from django.conf import settings
from django.db import models


INTERNAL_STATUS_CHOICES = [
    ("new", "New"),
    ("not_contacted", "Not Contacted"),
    ("attempted", "Attempted"),
    ("no_answer", "No Answer"),
    ("disconnected_number", "Disconnected Number"),
    ("wrong_number", "Wrong Number"),
    ("voicemail_left", "Voicemail Left"),
    ("gatekeeper_reached", "Gatekeeper Reached"),
    ("decision_maker_unavailable", "Decision Maker Unavailable"),
    ("decision_maker_reached", "Decision Maker Reached"),
    ("information_requested", "Information Requested"),
    ("email_requested", "Email Requested"),
    ("callback_requested", "Callback Requested"),
    ("follow_up", "Follow-Up Needed"),
    ("warm_lead", "Warm Lead"),
    ("hot_lead", "Hot Lead"),
    ("appointment_scheduled", "Appointment Scheduled"),
    ("appointment_completed", "Appointment Completed"),
    ("proposal_requested", "Proposal Requested"),
    ("proposal_sent", "Proposal Sent"),
    ("corporate_referral", "Corporate Referral"),
    ("existing_vendor", "Existing Vendor"),
    ("already_uses_ai", "Already Uses AI"),
    ("has_internal_marketing", "Has Internal Marketing"),
    ("not_interested", "Not Interested"),
    ("do_not_contact", "Do Not Contact"),
    ("closed_won", "Closed Won"),
    ("closed_lost", "Closed Lost"),
    ("duplicate", "Duplicate"),
    ("duplicate_review", "Duplicate Review"),
    ("permanently_closed", "Permanently Closed"),
    # Legacy platform statuses preserved for backward compatibility.
    ("contacted", "Contacted"),
    ("demo_sent", "Demo Sent"),
    ("client_onboarded", "Client Onboarded"),
]


TEMPERATURE_CHOICES = [
    ("cold", "Cold"),
    ("warm", "Warm"),
    ("hot", "Hot"),
    ("closed", "Closed"),
]


CLASSIFICATION_SOURCE_CHOICES = [
    ("manual", "Manual"),
    ("rule", "Rules Engine"),
    ("ai", "AI Assisted"),
    ("import", "Imported"),
]

class Company(models.Model):
    """A business shared by its contacts; access follows visible CRM leads."""

    name = models.CharField(max_length=200)
    match_key = models.CharField(max_length=64, unique=True, null=True, blank=True)
    zoominfo_id = models.CharField(max_length=120, unique=True, null=True, blank=True)
    industry = models.CharField(max_length=150, blank=True)
    website = models.URLField(blank=True)
    phone = models.CharField(max_length=80, blank=True)
    address = models.CharField(max_length=255, blank=True)
    city = models.CharField(max_length=120, blank=True)
    state = models.CharField(max_length=80, blank=True)
    zip_code = models.CharField(max_length=20, blank=True)
    country = models.CharField(max_length=120, blank=True)
    source_data = models.JSONField(default=dict, blank=True)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="owned_companies")
    claimed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name", "pk"]

    def __str__(self):
        return self.name


class CompanyIdentity(models.Model):
    key = models.CharField(max_length=64, primary_key=True)
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="identities")


class Lead(models.Model):
    company = models.ForeignKey(Company, on_delete=models.SET_NULL, null=True, blank=True, related_name="people")
    conversation = models.OneToOneField("assistant_ai.Conversation", null=True, blank=True, on_delete=models.SET_NULL, related_name="captured_lead")
    LEAD_TYPE_CHOICES = [("internal_sales","Internal Sales Lead"),("client_customer","Client Customer Lead")]
    STATUS_CHOICES = INTERNAL_STATUS_CHOICES
    client = models.ForeignKey("clients.ClientAccount", on_delete=models.CASCADE, null=True, blank=True, related_name="leads")
    ai_instance = models.ForeignKey("clients.AIInstance", on_delete=models.SET_NULL, null=True, blank=True, related_name="leads")
    lead_type = models.CharField(max_length=30, choices=LEAD_TYPE_CHOICES, default="internal_sales")
    name = models.CharField(max_length=150, blank=True)
    business_name = models.CharField(max_length=200, blank=True)
    industry = models.CharField(max_length=150, blank=True)
    phone = models.CharField(max_length=80, blank=True)
    email = models.EmailField(blank=True)
    website = models.URLField(blank=True)
    address = models.CharField(max_length=255, blank=True)
    city = models.CharField(max_length=120, blank=True)
    state = models.CharField(max_length=80, blank=True)
    zip_code = models.CharField(max_length=20, blank=True)
    point_of_contact = models.CharField(max_length=150, blank=True)
    contact_role = models.CharField(max_length=120, blank=True)
    source = models.CharField(max_length=150, blank=True)
    source_file = models.CharField(max_length=255, blank=True)
    source_sheet = models.CharField(max_length=150, blank=True)
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default="new")
    lead_temperature = models.CharField(max_length=20, choices=TEMPERATURE_CHOICES, default="cold")
    notes = models.TextField(blank=True)
    cleaned_notes = models.TextField(blank=True)
    notes_sensitive = models.BooleanField(default=False, help_text="Exclude the main notes from AI email context.")
    value = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    assigned_to = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    lead_generation_batch = models.ForeignKey(
        "LeadGenerationBatch",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="crm_leads",
    )
    follow_up_date = models.DateField(null=True, blank=True)
    imported_at = models.DateTimeField(null=True, blank=True)
    last_contact_at = models.DateTimeField(null=True, blank=True)
    next_follow_up_at = models.DateTimeField(null=True, blank=True)
    appointment_at = models.DateTimeField(null=True, blank=True)
    assessment_brief = models.JSONField(default=dict, blank=True)
    website_review = models.JSONField(default=dict, blank=True)
    business_verification = models.JSONField(default=dict, blank=True)
    classification_confidence = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    classification_source = models.CharField(max_length=20, choices=CLASSIFICATION_SOURCE_CHOICES, default="manual")
    needs_review = models.BooleanField(default=False)
    archived = models.BooleanField(default=False)
    duplicate_key = models.CharField(max_length=255, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["lead_type", "status"]),
            models.Index(fields=["lead_type", "lead_temperature"]),
            models.Index(fields=["lead_type", "archived", "created_at"]),
            models.Index(fields=["lead_type", "assigned_to", "created_at"]),
            models.Index(fields=["lead_type", "lead_generation_batch"]),
            models.Index(fields=["lead_type", "source_file"]),
            models.Index(fields=["lead_type", "source_file", "source_sheet", "archived"]),
            models.Index(fields=["client", "lead_type", "created_at"]),
            models.Index(fields=["ai_instance", "created_at"]),
            models.Index(fields=["assigned_to", "follow_up_date"]),
            models.Index(fields=["needs_review", "created_at"]),
        ]

    def __str__(self):
        return self.name or self.business_name or f"Lead {self.pk}"

class LeadZoomInfoProfile(models.Model):
    """Source data stays separate from the salesperson's working lead fields."""

    lead = models.OneToOneField(Lead, on_delete=models.CASCADE, related_name="zoominfo_profile")
    identity_key = models.CharField(max_length=160, unique=True)
    contact_id = models.CharField(max_length=120, blank=True, db_index=True)
    company_id = models.CharField(max_length=120, blank=True, db_index=True)
    data = models.JSONField(default=dict)
    imported_at = models.DateTimeField(auto_now=True)


class LeadUploadPreview(models.Model):
    """Private, short-lived upload used for a server-validated confirmation."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    original_filename = models.CharField(max_length=255)
    content = models.BinaryField(default=bytes)
    selected_sheet = models.CharField(max_length=150, blank=True)
    assigned_to = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="lead_upload_previews")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    confirmed_import = models.ForeignKey("LeadImport", on_delete=models.SET_NULL, null=True, blank=True)


class ZoomInfoSearch(models.Model):
    """Private search snapshot; a single enrichment reservation prevents repeat charges."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    kind = models.CharField(max_length=20, choices=[("companies", "Companies"), ("people", "People"), ("intent", "Intent signals")])
    criteria = models.JSONField(default=dict)
    form_values = models.JSONField(default=dict)
    exclude_major_chains = models.BooleanField(default=True)
    results = models.JSONField(default=list)
    page_number = models.PositiveIntegerField(default=1)
    page_size = models.PositiveSmallIntegerField(default=25)
    total_results = models.PositiveIntegerField(default=0)
    has_next = models.BooleanField(default=False)
    hidden_chains = models.PositiveIntegerField(default=0)
    selected_ids = models.JSONField(default=list)
    assigned_to = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="zoominfo_assignments")
    state = models.CharField(max_length=20, default="ready", choices=[
        ("ready", "Ready"), ("enriching", "Getting details"), ("complete", "Details received"),
        ("uncertain", "Check before retrying"), ("empty", "No full matches"),
    ])
    enrichment = models.JSONField(default=dict, blank=True)
    error = models.CharField(max_length=500, blank=True)
    error_details = models.JSONField(default=dict, blank=True)
    preview = models.ForeignKey(LeadUploadPreview, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)


class CompanyIntentSignal(models.Model):
    """Company research signals, distinct from contact activity or sales qualification."""

    source_key = models.CharField(max_length=64, unique=True)
    provider_id = models.CharField(max_length=500)
    zoominfo_company_id = models.CharField(max_length=120, db_index=True)
    company_name = models.CharField(max_length=200)
    website = models.URLField(blank=True)
    topic = models.CharField(max_length=300)
    category = models.CharField(max_length=300, blank=True)
    signal_date = models.DateTimeField(db_index=True)
    score = models.PositiveSmallIntegerField()
    audience_strength = models.CharField(max_length=20, blank=True)
    raw = models.JSONField(default=dict)
    saved_by = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name="saved_intent_signals", blank=True)
    captured_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-signal_date", "-score", "pk"]
        constraints = [models.CheckConstraint(condition=models.Q(score__lte=100), name="intent_score_max_100")]


class StaffMailbox(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sales_mailbox")
    email = models.EmailField(unique=True)
    google_subject = models.CharField(max_length=255, unique=True)
    refresh_token = models.TextField(editable=False)  # Encrypted using FIELD_ENCRYPTION_KEY.
    scopes = models.TextField(blank=True)
    active = models.BooleanField(default=True)
    connected_at = models.DateTimeField(auto_now=True)


class OutreachMessage(models.Model):
    """Reviewed message history. The current product generates copy-only email drafts."""
    STATUS_CHOICES = [("draft", "Draft"), ("sending", "Sending"), ("sent", "Submitted"),
                      ("failed", "Not sent"), ("unknown", "Check delivery"), ("marked_sent", "Manually marked sent"), ("discarded", "Discarded")]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name="outreach_messages")
    employee = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    channel = models.CharField(max_length=10, choices=[("email", "Email"), ("sms", "Text")])
    recipient = models.CharField(max_length=254)
    sender = models.CharField(max_length=254)
    subject = models.CharField(max_length=180, blank=True)
    body = models.TextField()
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default="draft")
    provider_id = models.CharField(max_length=120, blank=True, db_index=True)
    delivery_status = models.CharField(max_length=30, blank=True)
    error_message = models.CharField(max_length=255, blank=True)
    sms_consent_confirmed = models.BooleanField(default=False)
    activity = models.OneToOneField("LeadActivity", null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    generator_version = models.CharField(max_length=30, blank=True, db_index=True)
    subjects = models.JSONField(default=list, blank=True)
    signature = models.TextField(blank=True)
    original_output = models.JSONField(default=dict, blank=True)
    generation_options = models.JSONField(default=dict, blank=True)
    generator_model = models.CharField(max_length=100, blank=True)
    validation_result = models.CharField(max_length=30, blank=True)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL)
    saved_at = models.DateTimeField(null=True, blank=True)
    revision = models.PositiveIntegerField(default=0)
    feedback = models.CharField(max_length=12, blank=True)
    feedback_reason = models.CharField(max_length=40, blank=True)

    class Meta:
        ordering = ["-created_at"]


class SalesSMSContact(models.Model):
    phone = models.CharField(max_length=16, primary_key=True)
    opted_out = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)


class SalesSMSReply(models.Model):
    provider_id = models.CharField(max_length=120, unique=True)
    phone = models.CharField(max_length=16)
    body = models.TextField()
    received_at = models.DateTimeField(auto_now_add=True)


class LeadSheet(models.Model):
    """A private, ordered view of CRM records; values remain on the source records."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lead_sheets")
    title = models.CharField(max_length=150, default="Untitled lead sheet")
    kind = models.CharField(max_length=20, choices=[("leads", "Pipeline leads"), ("prospects", "Finder prospects")], default="leads")
    rows = models.JSONField(default=list)
    revision = models.PositiveIntegerField(default=0)
    last_mutation_id = models.UUIDField(null=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return self.title


class LeadNote(models.Model):
    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name="lead_notes")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    note = models.TextField()
    is_sensitive = models.BooleanField(default=False, help_text="Exclude from AI email context.")
    created_at = models.DateTimeField(auto_now_add=True)


class LeadGenerationBatch(models.Model):
    STATUS_CHOICES = [
        ("queued", "Queued"),
        ("generating", "Generating"),
        ("searching", "Searching"),
        ("deduplicating", "Deduplicating"),
        ("saving", "Saving"),
        ("completed", "Completed"),
        ("failed", "Failed"),
    ]

    employee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="lead_generation_batches")
    industry = models.CharField(max_length=150)
    location = models.CharField(max_length=180, blank=True)
    quantity_requested = models.PositiveIntegerField(default=0)
    exclude_major_chains = models.BooleanField(default=True)
    quantity_generated = models.PositiveIntegerField(default=0)
    duplicates_removed = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default="queued")
    progress_percent = models.PositiveSmallIntegerField(default=0)
    status_message = models.CharField(max_length=255, blank=True)
    provider_summary = models.JSONField(default=dict, blank=True)
    search_state = models.JSONField(default=dict, blank=True)
    run_token = models.UUIDField(null=True, blank=True)
    lease_expires_at = models.DateTimeField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    duration_seconds = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["employee", "created_at"]),
            models.Index(fields=["status", "created_at"]),
            models.Index(fields=["industry", "created_at"]),
        ]

    @property
    def is_open(self):
        return self.status in {"queued", "generating", "searching", "deduplicating", "saving"}

    @property
    def is_stalled(self):
        from django.utils import timezone
        if self.lease_expires_at:
            return self.is_open and self.lease_expires_at <= timezone.now()
        started = self.started_at or self.created_at
        deadline = 660 if self.quantity_requested > 20 else 180
        return bool(self.is_open and started and (timezone.now() - started).total_seconds() > deadline)

    @property
    def can_advance(self):
        from django.utils import timezone
        if not self.is_open or self.is_sample:
            return False
        if self.run_token and self.lease_expires_at and self.lease_expires_at > timezone.now():
            return False
        # Legacy in-flight searches have no lease. Give them their original
        # grace period before taking over after a deployment.
        return bool(self.search_state or self.status == "queued" or self.is_stalled)

    @property
    def is_sample(self):
        return "fallback_directory" in (self.provider_summary or {})

    def __str__(self):
        return f"Batch #{self.pk or 'new'} · {self.industry}"


class LeadStaging(models.Model):
    STATUS_CHOICES = [
        ("new", "New"),
        ("skipped", "Skipped"),
    ]

    batch = models.ForeignKey(LeadGenerationBatch, on_delete=models.CASCADE, related_name="staged_leads")
    business_name = models.CharField(max_length=200)
    phone_number = models.CharField(max_length=80, blank=True)
    email = models.EmailField(blank=True)
    website = models.URLField(blank=True)
    source_url = models.URLField(blank=True)
    address = models.CharField(max_length=255, blank=True)
    industry = models.CharField(max_length=150)
    city = models.CharField(max_length=120, blank=True)
    state = models.CharField(max_length=80, blank=True)
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default="new")
    notes = models.TextField(blank=True)
    website_review = models.JSONField(default=dict, blank=True)
    business_verification = models.JSONField(default=dict, blank=True)
    confidence_score = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    dedupe_key = models.CharField(max_length=255, blank=True, db_index=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="lead_staging_rows")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["created_by", "status", "created_at"]),
            models.Index(fields=["batch", "status"]),
            models.Index(fields=["industry", "created_at"]),
            models.Index(fields=["city", "state"]),
            models.Index(fields=["phone_number"]),
        ]

    def __str__(self):
        return f"{self.business_name} · {self.phone_number}"


class LeadImport(models.Model):
    STATUS_CHOICES = [
        ("uploaded", "Uploaded"),
        ("processed", "Processed"),
        ("needs_review", "Needs Review"),
        ("failed", "Failed"),
    ]
    uploaded_file = models.FileField(upload_to="crm/imports/", null=True, blank=True)
    original_filename = models.CharField(max_length=255)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    file_type = models.CharField(max_length=20, default="csv")
    sheet_names = models.JSONField(default=list, blank=True)
    row_count = models.PositiveIntegerField(default=0)
    imported_count = models.PositiveIntegerField(default=0)
    updated_count = models.PositiveIntegerField(default=0)
    skipped_count = models.PositiveIntegerField(default=0)
    duplicate_count = models.PositiveIntegerField(default=0)
    error_count = models.PositiveIntegerField(default=0)
    notes_analyzed_count = models.PositiveIntegerField(default=0)
    high_confidence_count = models.PositiveIntegerField(default=0)
    review_count = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default="uploaded")
    import_summary = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "created_at"]),
            models.Index(fields=["uploaded_by", "created_at"]),
        ]

    def __str__(self):
        return self.original_filename


class LeadActivity(models.Model):
    ACTIVITY_CHOICES = [
        ("imported_note", "Imported Note"),
        ("call", "Call"),
        ("email", "Email"),
        ("sms", "SMS"),
        ("follow_up", "Follow-Up"),
        ("status_change", "Status Change"),
        ("manual_note", "Manual Note"),
    ]
    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name="activities")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    is_sensitive = models.BooleanField(default=False, help_text="Exclude from AI email context.")
    raw_note = models.TextField(blank=True)
    cleaned_note = models.TextField(blank=True)
    inferred_status = models.CharField(max_length=30, choices=Lead.STATUS_CHOICES, default="new")
    lead_temperature = models.CharField(max_length=20, choices=TEMPERATURE_CHOICES, default="cold")
    confidence_score = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    contact_person = models.CharField(max_length=150, blank=True)
    contact_role = models.CharField(max_length=120, blank=True)
    activity_type = models.CharField(max_length=30, choices=ACTIVITY_CHOICES, default="imported_note")
    call_outcome = models.CharField(max_length=120, blank=True)
    follow_up_date = models.DateField(null=True, blank=True)
    classification_source = models.CharField(max_length=20, choices=CLASSIFICATION_SOURCE_CHOICES, default="rule")
    created_at = models.DateTimeField(auto_now_add=True)
    manually_reviewed = models.BooleanField(default=False)
    corrected_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="corrected_lead_activities",
    )
    original_import = models.ForeignKey(LeadImport, on_delete=models.SET_NULL, null=True, blank=True, related_name="activities")
    original_row_number = models.PositiveIntegerField(null=True, blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["inferred_status", "lead_temperature"]),
            models.Index(fields=["classification_source", "created_at"]),
        ]

    def __str__(self):
        return f"{self.lead} · {self.get_inferred_status_display()}"


class ClassificationCorrection(models.Model):
    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name="classification_corrections")
    activity = models.ForeignKey(LeadActivity, on_delete=models.SET_NULL, null=True, blank=True, related_name="corrections")
    original_status = models.CharField(max_length=30, choices=Lead.STATUS_CHOICES, blank=True)
    corrected_status = models.CharField(max_length=30, choices=Lead.STATUS_CHOICES)
    original_temperature = models.CharField(max_length=20, choices=TEMPERATURE_CHOICES, blank=True)
    corrected_temperature = models.CharField(max_length=20, choices=TEMPERATURE_CHOICES)
    original_cleaned_note = models.TextField(blank=True)
    corrected_cleaned_note = models.TextField(blank=True)
    corrected_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Correction for {self.lead}"

from .email_models import SalesEmailConfig, SalesEmailType, SalesEmailService, SalesProfile  # noqa: E402,F401


class SalesFollowUpPlan(models.Model):
    lead = models.OneToOneField(Lead, on_delete=models.CASCADE, related_name='follow_up_plan')
    plan = models.CharField(max_length=30)
    step = models.PositiveSmallIntegerField(default=0)
    active = models.BooleanField(default=True)
    next_due = models.DateField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    updated_at = models.DateTimeField(auto_now=True)


class SalesWorkSubmission(models.Model):
    nonce = models.UUIDField(unique=True)
    lead = models.ForeignKey(Lead, on_delete=models.SET_NULL, null=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    created_at = models.DateTimeField(auto_now_add=True)


from .enablement_models import OpportunityBrief, ProspectPage, ProspectPageEvent, SalesProposal


class CalendlyConnection(models.Model):
    # Credentials live only in environment variables, never in this record.
    subscription_uri = models.URLField(blank=True)
    signing_fingerprint = models.CharField(max_length=64, blank=True)
    user_uri = models.URLField(blank=True)
    organization_uri = models.URLField(blank=True)
    event_type_uri = models.URLField(blank=True)
    connected_at = models.DateTimeField(null=True, blank=True)
    last_received_at = models.DateTimeField(null=True, blank=True)


class AssessmentBooking(models.Model):
    invitee_uri = models.URLField(unique=True, max_length=500)
    event_uri = models.URLField(max_length=500)
    old_invitee_uri = models.URLField(blank=True, max_length=500)
    lead = models.ForeignKey(Lead, on_delete=models.SET_NULL, null=True, blank=True, related_name='calendar_bookings')
    credited_to = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    email = models.EmailField(blank=True)
    name = models.CharField(max_length=200, blank=True)
    starts_at = models.DateTimeField()
    status = models.CharField(max_length=20)
    provider_updated_at = models.DateTimeField()
    received_at = models.DateTimeField(auto_now=True)
    meeting_url = models.URLField(blank=True, max_length=1000)
    review_reason = models.CharField(max_length=250, blank=True)
    applied_at = models.DateTimeField(null=True, blank=True)
