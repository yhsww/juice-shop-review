"""Configuração do review-app (avaliação cega dos 140 cenários).

Valores sensíveis vêm do ambiente. O padrão é SEGURO: sem variáveis, DEBUG fica
desligado e o app recusa subir sem REVIEW_SECRET_KEY. O modo de desenvolvimento
só é ligado pelo manage.py (uso local) ou por REVIEW_DEBUG=true explícito; o
servidor web de produção (config/wsgi.py) nunca o liga sozinho.
"""
import os
from datetime import timedelta
from pathlib import Path

from django.utils.csp import CSP

BASE_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BASE_DIR.parent


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().casefold() in {"1", "true", "yes", "sim"}


DEBUG = _env_bool("REVIEW_DEBUG", False)
SECRET_KEY = os.getenv("REVIEW_SECRET_KEY") or (
    "dev-only-insecure-key" if DEBUG else None
)
if not SECRET_KEY:
    raise RuntimeError("Defina REVIEW_SECRET_KEY quando REVIEW_DEBUG=false.")

ALLOWED_HOSTS = [
    host.strip()
    for host in os.getenv("REVIEW_ALLOWED_HOSTS", "127.0.0.1,localhost").split(",")
    if host.strip()
]

# Identidade exibida na interface. O app é genérico; o estudo é configuração.
REVIEW_SITE_NAME = os.getenv("REVIEW_SITE_NAME", "Revisão de Cenários")
REVIEW_STUDY_NAME = os.getenv("REVIEW_STUDY_NAME", "OWASP Juice Shop")

# Artefatos do catálogo congelado (catalogo-v1), lidos sem alteração.
CATALOG_SCENARIOS_DIR = Path(os.getenv("REVIEW_SCENARIOS_DIR", REPO_DIR / "scenarios"))
CATALOG_HUMANIZED_DIR = Path(os.getenv("REVIEW_HUMANIZED_DIR", REPO_DIR / "reports" / "humanized"))
CATALOG_EXECUTIONS_DIR = Path(os.getenv("REVIEW_EXECUTIONS_DIR", REPO_DIR / "reports" / "executions"))

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "review",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "review.security.fetch_metadata.CrossSiteRequestGuardMiddleware",  # recusa pedidos de outros sites cedo
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "review.security.session_security.AbsoluteSessionTimeoutMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
    "review.security.headers.NoStoreForAuthenticatedMiddleware",
    "review.security.headers.ExtraSecurityHeadersMiddleware",
    "review.security.admin_guard.HideAdminMiddleware",  # depois dos cabeçalhos: o 404 dele também os recebe
    "review.security.http_methods.RejectUnusedHttpMethodsMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "review.views.errors.FriendlyErrorPagesMiddleware",  # por último: vê o 404/500 já convertido
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "review.views.chat.unread_messages",
                "review.views.context.site",
                "review.views.context.evaluator_names",
                "review.views.moderation.open_revisions",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": Path(os.getenv("REVIEW_DB_PATH", BASE_DIR / "db.sqlite3")),
        # IMMEDIATE: a transação reserva a escrita no início; requisições
        # simultâneas esperam (até "timeout" s) em vez de falhar com
        # "database is locked" (auditoria F-03).
        "OPTIONS": {"transaction_mode": "IMMEDIATE", "timeout": 20},
    }
}

# Cópias do banco (manage.py backup_db): fora do projeto e dos arquivos públicos.
REVIEW_BACKUP_DIR = Path(os.getenv("REVIEW_BACKUP_DIR", Path.home() / "backups-revisao"))

AUTH_USER_MODEL = "review.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "home"
LOGOUT_REDIRECT_URL = "login"

# Validade do link de convite (definir a própria senha). Vale uma vez só:
# depois que a senha é definida, o link deixa de funcionar.
PASSWORD_RESET_TIMEOUT = 7 * 24 * 60 * 60

# Bloqueio de login após senhas erradas (review/security.py).
LOGIN_LOCK_THRESHOLD = int(os.getenv("REVIEW_LOGIN_LOCK_THRESHOLD", "10"))
LOGIN_LOCK_WINDOW = timedelta(minutes=int(os.getenv("REVIEW_LOGIN_LOCK_MINUTES", "15")))

LANGUAGE_CODE = "pt-br"
TIME_ZONE = "America/Sao_Paulo"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
if not DEBUG:
    # Em produção, os arquivos estáticos ganham um hash no nome (app.3f2a….css):
    # depois de cada atualização, o navegador baixa a versão nova em vez de
    # usar a antiga do cache. Requer `python manage.py collectstatic`.
    STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.ManifestStaticFilesStorage"},
    }

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
X_FRAME_OPTIONS = "DENY"

# Política de conteúdo (auditoria F-05): só scripts, estilos, imagens e fontes
# do próprio site. Atributos style="" ficam liberados por causa das barras de
# progresso (largura calculada no servidor); <style> e <script> inline, não.
SECURE_CSP = {
    "default-src": [CSP.SELF],
    "script-src": [CSP.SELF],
    "style-src": [CSP.SELF],
    "style-src-attr": [CSP.UNSAFE_INLINE],
    "img-src": [CSP.SELF],
    "font-src": [CSP.SELF],
    "connect-src": [CSP.SELF],
    "object-src": [CSP.NONE],
    "base-uri": [CSP.NONE],
    "form-action": [CSP.SELF],
    "frame-ancestors": [CSP.NONE],
    "frame-src": [CSP.NONE],
    "worker-src": [CSP.NONE],
    "media-src": [CSP.NONE],
    "manifest-src": [CSP.SELF],
    "report-uri": ["/seguranca/csp/"],  # bloqueios vão para o log do servidor
}

# Páginas do site (fora do admin): Trusted Types. O navegador recusa qualquer
# tentativa de injetar código pelo JavaScript da página (DOM XSS), mesmo que um
# dia surja uma falha. O admin do Django fica só com a política acima.
SECURE_CSP_APP = {
    **SECURE_CSP,
    "require-trusted-types-for": ["'script'"],
    "trusted-types": [CSP.NONE],
}

# Envios grandes não chegam às views: comentários cabem com folga em 1 MB.
DATA_UPLOAD_MAX_MEMORY_SIZE = 1024 * 1024
DATA_UPLOAD_MAX_NUMBER_FIELDS = 500

# Avisos de segurança (ex.: script barrado pela CSP) no log do servidor.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"review.security": {"handlers": ["console"], "level": "WARNING", "propagate": False}},
}

# Sessão (auditoria F-08): expira após REVIEW_SESSION_IDLE_HOURS sem uso.
# Cada requisição renova o prazo, então quem está trabalhando não é desconectado.
SESSION_COOKIE_AGE = int(os.getenv("REVIEW_SESSION_IDLE_HOURS", "8")) * 3600
SESSION_SAVE_EVERY_REQUEST = True
# Limite absoluto desde o login; a renovação por atividade não estende este prazo.
REVIEW_SESSION_MAX_AGE = int(os.getenv("REVIEW_SESSION_MAX_AGE", str(12 * 3600)))
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = True

# Limite de gravações por usuário numa janela (auditoria F-10). As ações são as
# registradas na auditoria; acima do limite, a gravação é recusada com aviso.
REVIEW_RATE_WINDOW_MINUTES = int(os.getenv("REVIEW_RATE_WINDOW_MINUTES", "10"))
REVIEW_CSP_REPORT_RATE_LIMIT = max(1, int(os.getenv("REVIEW_CSP_REPORT_RATE_LIMIT", "60")))
REVIEW_CSP_REPORT_RATE_WINDOW = max(1, int(os.getenv("REVIEW_CSP_REPORT_RATE_WINDOW", "60")))
REVIEW_RATE_LIMITS = {
    "message_sent": int(os.getenv("REVIEW_RATE_MESSAGES", "30")),
    "note_added": int(os.getenv("REVIEW_RATE_NOTES", "60")),
    "decision_made": int(os.getenv("REVIEW_RATE_DECISIONS", "120")),
    "revision_requested": int(os.getenv("REVIEW_RATE_REVISION_REQUESTS", "30")),
    "save_evaluation": int(os.getenv("REVIEW_RATE_SAVES", "120")),
}

# IP real do visitante atrás do proxy (auditoria F-09). Vazio = usar REMOTE_ADDR.
# Só confie num cabeçalho que o proxy sempre reescreve; do contrário, o próprio
# cliente poderia forjar o IP gravado na auditoria.
REVIEW_CLIENT_IP_HEADER = ""

# Em desenvolvimento, mostrar a página técnica do Django nos erros (só para depurar).
REVIEW_TECHNICAL_ERRORS = _env_bool("REVIEW_TECHNICAL_ERRORS", False)

# Caminho do painel de administração (auditoria F-11). Em produção, prefira um
# caminho difícil de adivinhar, ex.: REVIEW_ADMIN_PATH=gestao-7f3k/. Quem não é
# administrador recebe 404 em qualquer URL desse caminho.
REVIEW_ADMIN_PATH = os.getenv("REVIEW_ADMIN_PATH", "admin/").strip("/") + "/"
if REVIEW_ADMIN_PATH == "/":
    raise RuntimeError("REVIEW_ADMIN_PATH não pode ser vazio.")

# HTTPS em produção (auditoria F-06). No PythonAnywhere o HTTPS termina no proxy,
# que informa o protocolo original em X-Forwarded-Proto. Para testar o modo de
# produção localmente sem HTTPS, use REVIEW_HTTPS=false.
if not DEBUG and _env_bool("REVIEW_HTTPS", True):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    REVIEW_CLIENT_IP_HEADER = os.getenv("REVIEW_CLIENT_IP_HEADER", "HTTP_X_REAL_IP")
    SECURE_SSL_REDIRECT = True
    SECURE_HSTS_SECONDS = int(os.getenv("REVIEW_HSTS_SECONDS", str(60 * 60 * 24 * 365)))
    # Subdomínio compartilhado (ex.: usuario.pythonanywhere.com): não cabe aplicar
    # HSTS a todos os subdomínios do provedor nem pedir inclusão na lista de preload.
    SILENCED_SYSTEM_CHECKS = ["security.W005", "security.W021"]
    # Prefixo __Host-: o navegador só aceita o cookie vindo deste host, com HTTPS e
    # sem Domain. Outro site do mesmo provedor (ex.: outro *.pythonanywhere.com)
    # não consegue plantar uma sessão ou um token CSRF aqui.
    SESSION_COOKIE_NAME = "__Host-sessionid"
    CSRF_COOKIE_NAME = "__Host-csrftoken"
    # Qualquer recurso pedido por http:// é trocado por https:// pelo navegador.
    SECURE_CSP = {**SECURE_CSP, "upgrade-insecure-requests": True}
    SECURE_CSP_APP = {**SECURE_CSP_APP, "upgrade-insecure-requests": True}
# Mensagens na sessão (apagada no login/logout), não em cookie: num navegador
# compartilhado, o aviso "avaliação salva" não passa para o próximo usuário.
MESSAGE_STORAGE = "django.contrib.messages.storage.session.SessionStorage"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
