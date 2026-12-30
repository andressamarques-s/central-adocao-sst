"""Configurações do Django. O que muda de ambiente para ambiente vem do backend/.env (modelo: env.exemplo)."""

from datetime import timedelta
from pathlib import Path
import os
import sys
from dotenv import load_dotenv
load_dotenv()
SOC_URL_WEBSERVICE = os.environ.get("SOC_URL_WEBSERVICE")
SOC_EMPRESA_CONTA = os.environ.get("SOC_EMPRESA_CONTA")
ASANA_TOKEN = os.environ.get("ASANA_TOKEN")
ID_PROJETO_ASANA = os.environ.get("ID_PROJETO_ASANA")
ID_COLUNA_AGENDADOS = os.environ.get("ID_COLUNA_AGENDADOS")
ID_COLUNA_REAGENDAR = os.environ.get("ID_COLUNA_REAGENDAR")
ID_COLUNA_FINALIZADO = os.environ.get("ID_COLUNA_FINALIZADO")
# Nos testes o Asana fica desligado: nenhum teste pode criar cartão de verdade no projeto da equipe
if sys.argv[1:2] == ["test"]:
    ASANA_TOKEN = None


BASE_DIR = Path(__file__).resolve().parent.parent

DEBUG = os.environ.get('DJANGO_DEBUG', '1') == '1'
# Sem DJANGO_SECRET_KEY só funciona em desenvolvimento (com DEBUG=0 o sistema não sobe)
SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY') or ('chave-so-para-desenvolvimento' if DEBUG else None)
if not SECRET_KEY:
    raise RuntimeError('Defina DJANGO_SECRET_KEY no backend/.env')
ALLOWED_HOSTS = [h.strip() for h in os.environ.get('DJANGO_ALLOWED_HOSTS', '').split(',') if h.strip()]
# Só em desenvolvimento: o site em :5173 repassa os pedidos ao Django e, sem isto, salvar dá erro 403 (CSRF)
CSRF_TRUSTED_ORIGINS = ['http://localhost:5173', 'http://127.0.0.1:5173', 'http://localhost:5174', 'http://127.0.0.1:5174'] if DEBUG else []

INSTALLED_APPS = [
    # Admin do Django com título, seções e telas próprias (config/administracao.py)
    'config.apps.AdministracaoConfig',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'rest_framework',
    'axes',  # Limitador de login (para evitar ataques de força bruta)
    'core',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    # Entrega os arquivos de /static/ também com DJANGO_DEBUG=0 (precisa ficar logo depois do SecurityMiddleware)
    'whitenoise.middleware.WhiteNoiseMiddleware',
    # Respostas grandes (convocação de todas as empresas: ~18 MB de JSON) vão comprimidas
    'django.middleware.gzip.GZipMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'config.administracao.AdministracaoEmPortugues',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'core.troca_senha.ExigirTrocaDeSenha',  # precisa vir depois da autenticação
    'core.carteira.FiltroDaCarteira',  # "Minha carteira": também depois da autenticação
    'core.registro_acessos.RegistrarAcessos',  # Registro de acessos: exportações e telas acompanhadas
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'axes.middleware.AxesMiddleware',  # Limitador de login (para evitar ataques de força bruta)
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        # Vem antes dos modelos dos apps: é o que deixa o /admin com a aparência do site
        'DIRS': [Path(__file__).resolve().parent / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'


DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
        # WAL: permite consultar o banco (site, DB Browser, Power BI) enquanto a sincronização grava
        'OPTIONS': {
            'init_command': 'PRAGMA journal_mode=WAL;',
            'transaction_mode': 'IMMEDIATE',
        },
    }
}
# Banco cifrado (SQLCipher): com BANCO_CHAVE no .env o arquivo só abre com a chave. Sem ela, SQLite comum
# (desenvolvimento). Para cifrar um banco que já existe: python manage.py cifrar_banco (core/banco_cifrado).
BANCO_CHAVE = os.environ.get('BANCO_CHAVE', '').strip()
if BANCO_CHAVE:
    DATABASES['default']['ENGINE'] = 'core.banco_cifrado'
    DATABASES['default']['OPTIONS']['chave'] = BANCO_CHAVE


AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]

AUTHENTICATION_BACKENDS = [
    'axes.backends.AxesStandaloneBackend',
    'django.contrib.auth.backends.ModelBackend',
]

AXES_FAILURE_LIMIT = 5  # número de tentativas de login antes de bloquear
AXES_COOLOFF_TIME = timedelta(minutes=15)  # tempo de bloqueio
AXES_LOCKOUT_PARAMETERS = [['username', 'ip_address']]  # bloqueia por usuário e IP
AXES_ENABLE_ADMIN = False  # usamos a nossa tela, em português (core/admin_bloqueios.py)
AXES_RESET_ON_SUCCESS = True  # entrar com a senha certa zera a contagem de erros

# Login (site e Administração): termina ao fechar o navegador e, de qualquer forma, um dia depois de entrar (o
# navegador que reabre as abas pode guardar o acesso). Antes eram 14 dias, demais para computador compartilhado.
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_COOKIE_AGE = 24 * 60 * 60


LANGUAGE_CODE = 'en-us'

# Horário de Brasília: os logs da rotina, o robô e as telas usam localtime()/localdate(). O banco continua em UTC (USE_TZ).
TIME_ZONE = 'America/Sao_Paulo'

USE_I18N = True

USE_TZ = True


STATIC_URL = 'static/'
# Em produção, `manage.py collectstatic` junta aqui a interface compilada e os arquivos do admin
STATIC_ROOT = BASE_DIR / 'staticfiles'

MAILERS = {
    'default': {
        'BACKEND': 'django.core.mail.backends.console.EmailBackend',
    },
}

# E-mail da convocação para as unidades (remetente fixo). Só envia se CONVOCACAO_EMAIL_HOST estiver no .env.
CONVOCACAO_EMAIL_REMETENTE = os.environ.get('CONVOCACAO_EMAIL_REMETENTE', '')
if os.environ.get('CONVOCACAO_EMAIL_HOST'):
    MAILERS['convocacao'] = {
        'BACKEND': 'django.core.mail.backends.smtp.EmailBackend',
        'OPTIONS': {
            'host': os.environ['CONVOCACAO_EMAIL_HOST'],
            'port': int(os.environ.get('CONVOCACAO_EMAIL_PORTA', '587')),
            'username': os.environ.get('CONVOCACAO_EMAIL_USUARIO', ''),
            'password': os.environ.get('CONVOCACAO_EMAIL_SENHA', ''),
            'use_tls': os.environ.get('CONVOCACAO_EMAIL_TLS', '1') == '1',
            'timeout': 60,
        },
    }

# Caixa de e-mail da enfermagem (envio da Conciliação de vidas às unidades): mesmo tipo de acesso (SMTP, porta 587 com TLS).
# Só funciona com ENFERMAGEM_EMAIL_HOST no .env; a senha fica só lá, nunca no banco.
ENFERMAGEM_EMAIL_REMETENTE = os.environ.get('ENFERMAGEM_EMAIL_REMETENTE', '')
if os.environ.get('ENFERMAGEM_EMAIL_HOST'):
    MAILERS['enfermagem'] = {
        'BACKEND': 'django.core.mail.backends.smtp.EmailBackend',
        'OPTIONS': {
            'host': os.environ['ENFERMAGEM_EMAIL_HOST'],
            'port': int(os.environ.get('ENFERMAGEM_EMAIL_PORTA', '587')),
            'username': os.environ.get('ENFERMAGEM_EMAIL_USUARIO', ''),
            'password': os.environ.get('ENFERMAGEM_EMAIL_SENHA', ''),
            'use_tls': os.environ.get('ENFERMAGEM_EMAIL_TLS', '1') == '1',
            'timeout': 60,
        },
    }
# Caixas com chave: {nome do acesso em MAILERS: endereço de quem envia}. Quem não está aqui (ou sem acesso configurado) só copia o texto.
CAIXAS_EMAIL = {'convocacao': CONVOCACAO_EMAIL_REMETENTE, 'enfermagem': ENFERMAGEM_EMAIL_REMETENTE}

# Interface (Vue): o build fica em frontend/dist e os arquivos dele são servidos em /static/
# Anexos do acompanhamento da homologação: fora do Git e só baixados por quem tem a tela liberada
ANEXOS_DIR = BASE_DIR / 'dados' / 'anexos'

FRONTEND_DIST = BASE_DIR.parent / 'frontend' / 'dist'
STATICFILES_DIRS = [FRONTEND_DIST] if FRONTEND_DIST.exists() else []

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': ['rest_framework.authentication.SessionAuthentication'],
    'DEFAULT_PERMISSION_CLASSES': ['rest_framework.permissions.IsAuthenticated'],
    'DEFAULT_RENDERER_CLASSES': ['rest_framework.renderers.JSONRenderer'],
}
