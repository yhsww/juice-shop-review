from django.conf import settings
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import path

from review.security import csp_report
from review.security.login_lockout import LoginForm
from review.views import accounts, chat, dashboards, evaluator, evidence, moderation, moderator, report, team

urlpatterns = [
    path("", accounts.home, name="home"),
    path("entrar/", auth_views.LoginView.as_view(template_name="review/login.html", authentication_form=LoginForm), name="login"),
    path("sair/", auth_views.LogoutView.as_view(), name="logout"),
    path("convite/<str:token>/", accounts.accept_invite, name="accept_invite"),
    path("senha/redefinir/<uidb64>/<token>/", accounts.SetPasswordFromInviteView.as_view(), name="set_password"),
    path("senha/", accounts.ChangePasswordView.as_view(), name="change_password"),
    path("cenarios/", evaluator.scenario_list, name="scenario_list"),
    path("cenarios/<str:scenario_id>/", evaluator.scenario_detail, name="scenario_detail"),
    path("cenarios/<str:scenario_id>/chamadas.json", evaluator.scenario_traffic, name="scenario_traffic"),
    path("capturas/<str:name>", evidence.screenshot, name="screenshot"),
    path("moderacao/", moderator.moderator_home, name="moderator_home"),
    path("mensagens/", chat.inbox, name="inbox"),
    path("cenarios/<str:scenario_id>/mensagens/", chat.evaluator_send, name="evaluator_send"),
    path("moderacao/cenarios/<str:scenario_id>/mensagens/<str:letter>/", chat.moderator_send, name="moderator_send"),
    path("moderacao/cenarios/<str:scenario_id>/notas/", chat.moderator_note, name="moderator_note"),
    path("moderacao/cenarios/<str:scenario_id>/decisao/", report.decide, name="moderator_decide"),
    path("moderacao/relatorio/", report.report_page, name="moderator_report"),
    path("moderacao/relatorio.csv", report.report_csv, name="moderator_report_csv"),
    path("moderacao/historico/", moderator.moderator_history, name="moderator_history"),
    path("moderacao/avaliadores/", team.team, name="moderator_team"),
    path("moderacao/avaliadores/convite/", team.team_invite, name="moderator_team_invite"),
    path("moderacao/avaliadores/convite/<int:pk>/cancelar/", team.team_cancel_invite, name="moderator_team_cancel"),
    path("moderacao/avaliadores/<int:pk>/senha/", team.team_reset, name="moderator_team_reset"),
    path("moderacao/avaliadores/<int:pk>/acesso/", team.team_access, name="moderator_team_access"),
    path("moderacao/comentarios/", moderation.comments, name="moderator_comments"),
    path("moderacao/cenarios/<str:scenario_id>/revisao/<str:letter>/", moderation.request_revision, name="request_revision"),
    path("moderacao/revisoes/<int:pk>/cancelar/", moderation.cancel_request, name="cancel_request"),
    path("moderacao/dashboards/", dashboards.moderator_dashboards, name="moderator_dashboards"),
    path("moderacao/dashboards/<str:section>/", dashboards.moderator_dashboards, name="moderator_dashboards_section"),
    path("moderacao/cenarios/", moderator.moderator_scenario_list, name="moderator_scenario_list"),
    path("moderacao/cenarios/<str:scenario_id>/", moderator.moderator_scenario_detail, name="moderator_scenario_detail"),
    path("moderacao/har/<str:scenario_id>/", evidence.har_download, name="har_download"),
    path("seguranca/csp/", csp_report.csp_report, name="csp_report"),
    path(settings.REVIEW_ADMIN_PATH, admin.site.urls),
]
