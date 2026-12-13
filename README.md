# Juice Shop Review

[![Testes](https://github.com/yhsww/juice-shop-review/actions/workflows/tests.yml/badge.svg)](https://github.com/yhsww/juice-shop-review/actions/workflows/tests.yml)

Site em Django para **revisão cega** de 140 cenários de teste do [OWASP Juice Shop](https://github.com/juice-shop/juice-shop). Duas pessoas avaliam cada cenário sem ver a resposta uma da outra, e uma moderação compara as avaliações passo a passo.

Este projeto é um desdobramento de [juice-shop-execution](https://github.com/yhsww/juice-shop-execution): a automação gera as evidências e os textos, e este site permite avaliá-los.

![Tela de entrada](review-app/docs/imagens/entrar-novo.png)

## Sumário

- [Funcionalidades](#funcionalidades)
- [Stack](#stack)
- [Rodando localmente](#rodando-localmente)
- [Configuração](#configuração)
- [Segurança](#segurança)
- [Testes](#testes)
- [Organização](#organização)
- [Relação com a automação](#relação-com-a-automação)

## Funcionalidades

**Avaliadores (A e B)**
- Cada cenário mostra o texto, as capturas de tela e as chamadas de API de cada passo.
- Veredito em três níveis: conforme, conforme com ressalvas ou não conforme.
- Comentário geral e por passo.
- Um não acessa o que o outro escreveu; o filtro é feito no servidor e é testado.

**Moderação**
- Comparação lado a lado, com notas por passo.
- Pedidos de revisão e conversa separada com cada avaliador.
- Veredito final e relatório em página, PDF e CSV.
- Dashboards com andamento e concordância percentual entre os avaliadores.
- Convite e suspensão de avaliadores.

**Administração:** apenas contas e convites.

As telas funcionam em computador, tablet e celular, com tema claro e escuro.

![Comparação das avaliações](review-app/docs/imagens/comparacao.png)

![Dashboards da moderação](review-app/docs/imagens/dashboards.jpg)

## Stack

| Área | Tecnologias |
|---|---|
| Servidor | Python 3.12+ (testado em 3.13), Django 6.1 |
| Banco | SQLite, com triggers que protegem o histórico |
| Interface | HTML, CSS e JavaScript sem framework |
| CI | GitHub Actions |

## Rodando localmente

```powershell
cd review-app
pip install -r requirements-dev.txt
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

O `seed_demo` cria as contas `avaliador_a`, `avaliador_b` e `moderador` e mostra a senha no terminal. Ele só funciona em modo de desenvolvimento.

Para testar com HTTPS, `python manage.py runhttps` sobe o site em `https://localhost:8443` com um certificado válido só para localhost.

## Configuração

As opções vêm de variáveis de ambiente `REVIEW_*`, lidas em [review-app/config/settings.py](review-app/config/settings.py). Em produção, defina pelo menos:

| Variável | Função |
|---|---|
| `REVIEW_SECRET_KEY` | chave do Django (obrigatória) |
| `REVIEW_ALLOWED_HOSTS` | domínios aceitos |
| `REVIEW_ADMIN_PATH` | endereço do painel de administração |

No servidor, instale apenas `requirements.txt`.

## Segurança

- HTTPS forçado com HSTS e cookies `__Host-`.
- Content Security Policy com Trusted Types.
- Recusa de requisições vindas de outros sites (Fetch Metadata) e proteção CSRF.
- Bloqueio após tentativas de login erradas e limite de frequência de gravações.
- Painel de administração escondido.
- Histórico de avaliações e auditoria que o próprio banco impede de alterar.

## Testes

```powershell
cd review-app
python manage.py test review
```

Rodam no GitHub Actions a cada push na `main` e em pull requests, junto com os testes da automação herdada.

## Organização

```text
review-app/          o site
  config/            settings, urls e wsgi
  review/            telas, moderação, relatório, auditoria e testes
scenarios/           catálogo dos cenários (da automação)
reports/             evidências e textos avaliados (da automação)
automation/, reporting/, run.py   automação herdada
```

O site só lê `scenarios/` e `reports/`; nada ali é alterado.

## Relação com a automação

Alterações na automação são feitas em [juice-shop-execution](https://github.com/yhsww/juice-shop-execution) e trazidas para cá:

```powershell
git remote add upstream https://github.com/yhsww/juice-shop-execution.git
git fetch upstream
git merge upstream/main
```

A documentação da automação está em [docs/guia-automacao.md](docs/guia-automacao.md).

## Aviso

O Juice Shop é vulnerável de propósito. Rode-o apenas em ambiente local.
