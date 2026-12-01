# Prospect sales workspace

Open an internal sales lead and choose **Sales workspace**, or use **Prepare brief & demo** beside a person in Companies & people. Access follows the existing assigned-lead / sales-manager permissions.

## Opportunity brief

Generate up to three operational hypotheses, discovery questions and next steps from the saved CRM record. Each hypothesis references a numbered source in the expandable source record. Sources include non-sensitive notes and activities, discovery fields, current-website scan findings, and saved ZoomInfo company research signals. No new ZoomInfo requests or website crawls happen during generation. Source statements are not independently verified; intent remains company-level research, not an inquiry or buying commitment.

The employee reviews the brief. Refreshing creates another record; it never overwrites previous source snapshots. A source or assignment change while generation is running discards the result. Private notes, pricing and credential-marked content are excluded from AI input. No generated content is automatically published or sent.

## Prospect demo page

Choose the business name, headline, introduction, opportunity and industry experience. Save a draft and preview it. Publishing requires explicit review of that customer-facing copy. The public page uses a separate published snapshot, so draft edits do not silently alter a shared page.

The page presents the existing Guru avatar and voice with only the approved page context, the matching industry demo, and a rep-attributed Growth Assessment CTA. A published automotive experience uses the existing dealership/CRM demo and its rep share attribution; otherwise the industry demo is used. All examples remain clearly fictional, not a claim that the prospect already has an installation. Guru retains existing consent, Type/Speak modes, name memory, navigation and demo handoff behavior.

Share links are unlisted, not password-protected: anyone holding the link can read the approved copy. Links expire after 1–90 days, default 30. Revoking rotates the token; an old link cannot revive on republish. Closed/restricted leads, inactive publishers, and a rep losing access to a reassigned lead make the page unavailable. No CRM contact details, private brief, proposal or pricing are embedded in it. Public pages have no tracking snippet, use no-referrer/no-store/noindex headers and are absent from the sitemap.

Page views, demo opens and booking clicks are anonymous counts deduplicated per browser, event and day. Staff visits are excluded; counts can still include bots and are not verified people or appointments. These are separate from call/activity counters. Confirmed booking information remains in the existing CRM/Calendly/office flows. The page's calendar CTA and Guru's calendar navigation preserve lead/rep attribution. Guided navigation inside Guru is not counted as a page-button click.

When the existing copy-only email generator includes a demo, it uses this lead's current published prospect page if available. It falls back to the existing demo links when unavailable. No emails are automatically sent.

## Specialist proposal

The existing `can_manage_pricing()` permission controls this workspace (owner, or authorized AI Specialist). Ordinary reps cannot read proposal content or submit its actions. Lead ownership restrictions still apply.

**Draft scope with Guru** requires a reviewed, current opportunity brief. It drafts operational sections only, keeps specialist-entered pricing out of AI input, and returns an unsaved form for review. The specialist completes or edits the scope, integrations to verify, phases, timeline/dependencies, measurement, assumptions, exclusions and custom pricing. Saving requires a past Growth Assessment timestamp and confirmation that the assessment took place and the pricing was discussed there. This is an explicit specialist attestation, not independent proof of attendance.

Each save makes an immutable content version. Approval is a separate action on the latest version; editing an approved proposal creates a new unapproved version. Concurrent edits are rejected instead of replacing another specialist's changes. The print view labels drafts and superseded versions and can be saved to PDF using the browser. Approval does not send a document, sign an agreement, charge anyone or change the lead to won.

## Deployment and verification

Run the normal deployment migrations (`python manage.py migrate`); CRM migration `0026_sales_enablement` creates the four workspace models. Existing account/CRM migrations must also be applied. No new credentials are required: brief and scope generation use the existing `PLATFORM_OPENAI_API_KEY` (or `OPENAI_API_KEY` fallback), `SALES_EMAIL_MODEL` and shared usage controls. Guru uses the existing Runway avatar; no voice override or avatar update is introduced.

AI calls have an 18-second timeout with no automatic retries; per-user hourly limits are 20 briefs and 12 scope drafts, in addition to existing daily limits. Provider failures display a specific safe explanation, preserve entered form content and never insert fictional AI results. Manual page editing and proposal entry remain available without a local AI key.

Verify with `python manage.py test crm.test_enablement crm.test_sales_email crm.test_selling assistant_ai.test_concierge_context`. The isolated visual preview database under `.local-artifacts/enablement-qa/` contains explicitly fictional fixtures; it is not a production import. Live generation and spoken audio need a credentialed deployment check; mocked provider tests do not verify provider output quality or live audio.
