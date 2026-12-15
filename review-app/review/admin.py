"""Admin: convites e contas.

Avaliações e auditoria ficam fora do admin de propósito: o admin mostraria as
avaliações dos dois avaliadores juntas e permitiria editar o histórico.

Contas não são criadas aqui. O administrador gera um convite para um papel e
quem o recebe escolhe usuário e senha (views.accept_invite).
"""
from django import forms
from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin

from review.services.audit import record
from review.services.invites import invite_url, reset_url, role_taken
from review.models import AuditEvent, Invite, User
from review.security.login_lockout import AdminLoginForm


class InviteForm(forms.ModelForm):
    class Meta:
        model = Invite
        fields = ("role",)

    def clean_role(self):
        role = self.cleaned_data["role"]
        if role_taken(role):
            raise forms.ValidationError("Já existe uma conta ativa com este papel.")
        return role


@admin.register(Invite)
class InviteAdmin(admin.ModelAdmin):
    form = InviteForm
    list_display = ("role", "status_label", "created_at", "expires_at", "used_by", "used_at")
    list_filter = ("role",)
    fields = ("role",)

    @admin.display(description="situação")
    def status_label(self, invite):
        return invite.status

    def save_model(self, request, obj, form, change):
        invite, token = Invite.issue(form.cleaned_data["role"], created_by=request.user)
        # O admin registra e redireciona usando `obj`: copia o convite já salvo.
        obj.__dict__.update({k: v for k, v in invite.__dict__.items() if not k.startswith("_")})
        record(request, AuditEvent.Action.INVITE_CREATED, role=invite.role, invite=invite.pk)
        messages.warning(
            request,
            f"Convite de {invite.get_role_display()} — copie agora, este link não será mostrado de novo "
            f"(vale 7 dias, uma única vez): {invite_url(request, token)}",
        )

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        # Pode cancelar um convite ainda não usado; um convite usado é histórico.
        return obj is None or obj.used_at is None


@admin.register(User)
class ReviewUserAdmin(UserAdmin):
    list_display = ("username", "first_name", "role", "is_active", "last_login")
    list_filter = ("role", "is_active")
    fieldsets = UserAdmin.fieldsets + (("Papel na avaliação", {"fields": ("role",)}),)
    actions = ["generate_reset_link"]

    def has_add_permission(self, request):
        return False  # contas nascem de convites

    @admin.action(description="Gerar link para redefinir a senha")
    def generate_reset_link(self, request, queryset):
        for user in queryset:
            record(request, AuditEvent.Action.INVITE_CREATED, reset_for=user.username)
            messages.warning(
                request,
                f"Link para {user.username} redefinir a senha (vale 7 dias, uma única vez): {reset_url(request, user)}",
            )


# Só o superusuário (a conta de administração) entra no /admin/. Avaliadores e
# moderador nunca têm acesso a convites e contas, mesmo se marcados como equipe.
admin.site.has_permission = lambda request: request.user.is_active and request.user.is_superuser
admin.site.site_header = "Administração · convites e contas"
admin.site.site_url = "/"  # "Ver o site" volta para o app
admin.site.login_form = AdminLoginForm  # mesmo bloqueio por tentativas do login do app
