from django import forms
from django.utils import timezone
from core.demo_profiles import profiles
from .email_generator.context import SENSITIVE
from .email_generator.policy import PRICING, CLAIMS


class ProspectPageForm(forms.Form):
    revision = forms.IntegerField(min_value=0, widget=forms.HiddenInput, initial=0)
    business = forms.CharField(label='Business name to display', max_length=160)
    headline = forms.CharField(max_length=120, initial='Meet your next AI employee.')
    introduction = forms.CharField(max_length=650, widget=forms.Textarea(attrs={'rows': 3}), help_text='Customer-facing copy only. Describe a possibility, without claiming unverified findings.')
    opportunity = forms.CharField(label='Opportunity to explore', max_length=300, widget=forms.Textarea(attrs={'rows': 2}))
    demo = forms.ChoiceField(label='Industry experience')
    days = forms.IntegerField(label='Link lifetime (days)', initial=30, min_value=1, max_value=90)
    reviewed = forms.BooleanField(required=False, label='I reviewed this customer-facing copy and it is appropriate to share. No private notes, promises or pricing are included.')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['demo'].choices = [(p['slug'], p['industry']) for p in profiles()]

    def clean(self):
        data = super().clean()
        for key in ('headline', 'introduction', 'opportunity'):
            value = data.get(key, '')
            if PRICING.search(value) or CLAIMS.search(value) or SENSITIVE.search(value):
                self.add_error(key, 'Remove pricing, guarantees or sensitive material from the shared page.')
        return data


PROPOSAL_FIELDS = {
    'workflow': 'Current workflow & business need',
    'recommended_build': 'Recommended implementation',
    'integrations': 'Systems & integrations (confirm feasibility)',
    'phases': 'Implementation phases & responsibilities',
    'timeline': 'Proposed timeline & dependencies',
    'success_criteria': 'Success criteria & how we measure them',
    'assumptions': 'Assumptions & client responsibilities',
    'exclusions': 'Out of scope',
    'custom_pricing': 'Custom pricing discussed during the Growth Assessment',
}


class ProposalForm(forms.Form):
    base_version = forms.IntegerField(min_value=0, initial=0, widget=forms.HiddenInput)
    assessment_at = forms.DateTimeField(label='Growth Assessment date & time', widget=forms.DateTimeInput(attrs={'type': 'datetime-local'}, format='%Y-%m-%dT%H:%M'))
    assessment_confirmed = forms.BooleanField(label='As the authorized AI Specialist, I confirm this Growth Assessment took place and this pricing was discussed during it.')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for key, label in PROPOSAL_FIELDS.items():
            self.fields[key] = forms.CharField(label=label, max_length=4000, widget=forms.Textarea(attrs={'rows': 3}))

    def clean_assessment_at(self):
        value = self.cleaned_data['assessment_at']
        if value > timezone.now():
            raise forms.ValidationError('Record an assessment that has taken place; pricing is not prepared ahead of the assessment.')
        return value
