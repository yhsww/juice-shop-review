# Juice Shop Review

[![Testes](https://github.com/yhsww/juice-shop-review/actions/workflows/tests.yml/badge.svg)](https://github.com/yhsww/juice-shop-review/actions/workflows/tests.yml)

O **Juice Shop Review** é um site em Django para a **revisão cega** de cenários de teste do [OWASP Juice Shop](https://github.com/juice-shop/juice-shop). Duas pessoas avaliam cada cenário sem ver a resposta uma da outra, e uma moderação compara as avaliações passo a passo.

Ele é a segunda etapa do [juice-shop-scenario-runner](https://github.com/yhsww/juice-shop-scenario-runner): a automação executa os cenários e grava evidências e textos; este site lê esse material e permite avaliá-lo.

![Tela de entrada](review-app/docs/imagens/entrar-novo.png)

## O que ele faz

- **Avaliadores (A e B):** abrem cada cenário, veem o texto, as capturas de tela e as chamadas de API de cada passo, escolhem um veredito e deixam comentários. Um avaliador nunca acessa o que o outro escreveu.
- **Moderação:** compara as avaliações lado a lado, pede revisões, conversa com cada avaliador, registra o veredito final e gera o relatório (página, PDF e CSV). Os dashboards e o relatório mostram o andamento e a concordância entre avaliadores (percentual e kappa de Cohen).
- **Administração:** contas e convites.

![Comparação das avaliações](review-app/docs/imagens/comparacao.png)

## Requisitos

- Python 3.12 ou superior (testado em 3.13)
- Nenhum serviço externo: o banco é SQLite

## Como executar

```bash
cd review-app
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

O site abre em `http://127.0.0.1:8000`. O comando `seed_demo` cria as contas `avaliador_a`, `avaliador_b` e `moderador` e mostra a senha no terminal; ele só funciona em modo de desenvolvimento.

Para testar com HTTPS local:

```bash
python manage.py runhttps
```

O site sobe em `https://localhost:8443`.

## Configuração

As opções vêm de variáveis de ambiente `REVIEW_*`, lidas em [review-app/config/settings.py](review-app/config/settings.py). Em produção, defina pelo menos:

| Variável | Função |
|---|---|
| `REVIEW_SECRET_KEY` | chave do Django (obrigatória) |
| `REVIEW_ALLOWED_HOSTS` | domínios aceitos |
| `REVIEW_ADMIN_PATH` | endereço do painel de administração |

No servidor, instale apenas `requirements.txt`.

## Testes

```bash
cd review-app
python manage.py test review
```

Os testes também rodam no GitHub Actions a cada push na `main` e em pull requests.

## Organização

```text
review-app/
  manage.py
  config/               configuração do Django: settings, urls, wsgi e asgi
  review/               o app
    domain/             cálculos puros, sem Django: concordância percentual, kappa de Cohen e geometria dos gráficos
    infrastructure/     leitura dos arquivos de cenários e evidências (catalog)
    services/           auditoria, controle de acesso por papel e convites
    security/           proteções: cabeçalhos, CSRF entre sites, sessão, limites de uso, bloqueio de login
    views/              telas e rotas, separadas por papel
      accounts.py         entrada no site, convites e senha
      evaluator.py        telas do avaliador
      moderator.py        painel, histórico e comparação do moderador
      dashboards.py       dashboards da moderação
      evidence.py         capturas de tela e HAR
      chat.py             conversas e notas
      moderation.py       pedidos de revisão
      report.py           veredito final e relatório
      team.py             equipe de avaliadores
    models.py           modelos e regras que o banco garante
    migrations/         migrações do banco
    templates/ static/  HTML, CSS, JavaScript e fontes
    management/         comandos: seed_demo, runhttps, backup_db
    tests/              testes, agrupados por área
  docs/imagens/         imagens deste README
scenarios/              catálogo dos cenários (gerado pela automação)
reports/                evidências e textos avaliados (gerados pela automação)
```

A dependência entre as camadas segue uma direção: `domain` não conhece Django nem as outras camadas; `infrastructure`, `services` e `security` não conhecem as telas. O teste `review/tests/test_architecture.py` verifica isso.

O site só lê `scenarios/` e `reports/`; nada ali é alterado por ele.

## Aviso

O Juice Shop é vulnerável de propósito. Rode-o apenas em ambiente local.
