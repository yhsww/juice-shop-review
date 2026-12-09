# Relatório AMBOLS: engenharia reversa de requisitos sobre o OWASP Juice Shop

Atualizado em 2026-12-03, com base na versão mais recente do repositório `juice-shop-execution` (branch main, commit de9e3c8, de 01/12/2026). A metodologia ainda será revista.

## Estado atual
- Automação: Python e Playwright (Chromium) executam os cenários na interface real do Juice Shop. Cada passo gera captura de tela, JSON, Markdown e HAR com o tráfego de API, já mascarado.
- Cenários: 140 no total, sendo 78 de base e 62 complementares (fluxos alternativos, ação sem login, dados inválidos e comportamentos incoerentes com uma loja de sucos). Por domínio: ADM 8, CAR 15, CAT 29, CHK 44, IDT 28 e PER 16.
- Última execução completa: 28/11/2026, no Juice Shop v20.3.0 com o banco recém-reiniciado. Resultado: 140 de 140 aprovados (`resultados/juice-shop-execution/cenarios.csv`). O detalhe de cada passo está em `passos.csv`.
- Papel da LLM: só redige o texto a partir da evidência. Quem decide se o cenário passou é a execução.
  - Os 140 textos foram gerados pelo `claude-sonnet-5`, com a versão 4 do prompt, a partir do catálogo e da evidência textual, sem imagens.
  - Cada texto guarda uma impressão digital (catálogo + evidência + versão do prompt + modelo).
- Avaliação: há um site de revisão (Django) para avaliação cega por dois avaliadores (A e B) e uma moderação.
  - Veredito em três níveis: conforme, conforme com ressalvas, não conforme.
  - A concordância é medida em percentual, e há trilha de auditoria.
  - O repositório não contém avaliações realizadas.
- Ambiente: imagem Docker fixada `bkimminich/juice-shop:v20.3.0`, Docker Compose, Python e Playwright. A origem da configuração e o commit de referência estão registrados.

## Pendências da reunião

| # | Pendência | Situação | O que existe | O que falta |
|---|---|---|---|---|
| 1 | Aplicar e apresentar um piloto bem estruturado | Parcial | Execução completa dos 140 cenários (140/140, 28/11), relatórios DOCX e CSV | Protocolo escrito do piloto (objetivo, amostra, critério de sucesso) e piloto da avaliação humana no site de revisão |
| 2 | Qual modelo e por quê | Parcial | `claude-sonnet-5` gerou os 140 textos; o papel do modelo é só redigir; o código aceita outros provedores | Justificar a escolha do modelo frente às alternativas e registrar a versão e a data de uso |
| 3 | Qual o prompt | Resolvida | Prompt de sistema versionado (`reporting/llm/prompt.py`, versão 4) e impressão digital por texto | Levar o prompt para o texto da metodologia ou para um apêndice |
| 4 | Como foi feito | Resolvida | Guia da automação: catálogo → execução → evidências → humanização → DOCX/CSV, com rastreabilidade | Nada essencial |
| 5 | Ambiente | Resolvida, com ressalvas | Imagem fixada v20.3.0, Compose, `.env.example`, dependências declaradas | Registrar as versões efetivas usadas na execução (Python, Playwright, Chromium, máquina). Os documentos citam Python 3.10+ e 3.12+ |
| 6 | Justificar a avaliação e treinar os avaliadores | Parcial | Revisão cega A/B, moderação, veredito em três níveis, concordância percentual, auditoria | Justificar o critério e a escala do veredito, escrever o guia do avaliador, fazer o treino e a calibração com exemplos, executar a avaliação e reportar a concordância |
| 7 | Descrever como foi feita a automação | Resolvida | README, guia da automação e README do site de revisão | Nada essencial |

**Resumo:** os itens 3, 4 e 7 estão resolvidos e o 5 está resolvido com ressalvas. Os itens 1, 2 e 6 estão parciais: a automação e a infraestrutura existem, mas faltam o protocolo do piloto, a justificativa do modelo e a avaliação humana em si, com guia e treino dos avaliadores.

## Problemas encontrados
- A automação anterior (`ambols-ai-agent`) quebra antes do primeiro passo (`NameError` em `ai/scenarios/runner.py:174`). Ela foi substituída por este repositório e não precisa ser corrigida, se essa linha for mesmo descartada.

## Decisões que dependem do pesquisador
- Confirmar que `juice-shop-execution` é a automação oficial da pesquisa.
- Justificar o uso do `claude-sonnet-5`, ou trocar de modelo.
- Quem são os avaliadores A e B, quem modera e qual percentual de concordância é aceitável.
- Quais cenários entram no piloto da avaliação.

## Próximos passos
1. Escrever o protocolo do piloto: amostra de cenários, critério de sucesso e prazos.
2. Escrever o guia do avaliador, com a justificativa do veredito em três níveis e exemplos de cada nível.
3. Treinar e calibrar os avaliadores numa amostra pequena e medir a concordância.
4. Executar a avaliação completa e registrar a concordância.
5. Registrar a justificativa do modelo e as versões do ambiente usadas na execução.

Nenhum resultado aqui deve ser tratado como definitivo.
