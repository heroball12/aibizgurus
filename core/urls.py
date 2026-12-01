from django.urls import path, include
from django.views.generic import TemplateView
from . import views, demo_views, booking_views
from crm import enablement_views
urlpatterns = [
    path('for/<uuid:token>/', enablement_views.prospect_page, name='prospect_page'),
    path('for/<uuid:token>/<str:kind>/', enablement_views.prospect_action, name='prospect_action'),
    path("healthz/", views.healthz, name="healthz"),
    path("robots.txt", views.robots_txt, name="robots_txt"),
    path("sitemap.xml", views.sitemap_xml, name="sitemap_xml"),
    path("", views.home, name="home"),
    path("privacy-policy/", TemplateView.as_view(template_name="core/privacy_policy.html"), name="privacy_policy"),
    path("terms-of-service/", TemplateView.as_view(template_name="core/terms_of_service.html"), name="terms_of_service"),
    path("solutions/", views.solutions, name="solutions"),
    path("solutions/<slug:slug>/", views.solution_detail, name="solution_detail"),
    path("ai-employees/", views.ai_employees, name="ai_employees"),
    path("industries/", views.industries, name="industries"),
    path("demo/chat/", demo_views.demo_chat, name="demo_chat"),
    path("demo/automotive/", include("core.experience.urls")),
    path("demo/cannabis/knowledge/", demo_views.cannabis_library, name="cannabis_knowledge"),
    path("demo/", views.demo, name="demo"),
    path("pricing/", views.pricing, name="pricing"),
    path("case-studies/", views.case_studies, name="case_studies"),
    path("growth-assessment/", booking_views.assessment, name="growth_assessment"),
    path("growth-assessment/confirmed/<str:token>/", booking_views.confirmation, name="office_confirmation"),
    path("owner/calendar/", booking_views.owner_calendar, name="office_calendar"),
    path("request-consultation/", views.consultation_request, name="consultation_request"),
]
