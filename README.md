# Central de Adoção SST

Sistema web que consolida, num banco próprio, os dados de um ERP de Saúde e Segurança do Trabalho (SST) e mostra
**como cada empresa e unidade usa os módulos**: última movimentação, situação (ATIVO / ATENÇÃO / OCIOSO), quantidade
no período e evolução mês a mês. Também traz indicadores de SST: convocação de exames, EPI, vidas ativas,
treinamentos, questionários e atestados.

> **Projeto de portfólio.** Todos os dados deste repositório são **fictícios** (empresas, pessoas, CNPJs, e-mails
> e logos). Nada aqui vem de um cliente ou de uma organização real. O comando `popular_dados_ficticios` gera a demonstração.

## O que o projeto faz

- **Painel de adoção** por empresa e unidade: classifica cada módulo pelos dias desde a última movimentação
  (até 60 dias = ATIVO, até 90 = ATENÇÃO, acima disso = OCIOSO) e calcula amplitude e vitalidade.
- **Sincronização automática** com a API do ERP (Exporta Dados) e, para o que não tem API, com um **robô de navegador**
  (Playwright) que nunca resolve captcha: ele para, avisa e continua quando uma pessoa entra.
- **Histórico**: cadastros ficam versionados e os registros são gravados sem duplicar (upsert por chave natural).
- **Convocação de exames** por período, com exportação em Excel e PDF e envio por e-mail às unidades.
- **Relatório de adoção** em HTML e PDF, **ficha de homologação** da unidade, questionários com acompanhamento,
  contatos das unidades, conciliação de vidas e emissão de **certificados e declarações de curso** em PDF.
- **Implantação e treinamentos**: registro de treinamentos por unidade, previsão e **agenda** (lista e quadro por
  situação, com reagendamento e comprovante), **painel de implantação** com gráficos editáveis pelo gestor e
  integração opcional com o **Asana** (cada agendamento vira um cartão que muda de coluna sozinho).
- **Segurança do Trabalho**: **riscos por unidade** (cargos com e sem risco cadastrado e cargos com funcionários
  sem risco) com exportação em Excel, e relatório de **presença em treinamentos** com painel e envio por e-mail.
- **Avisos e acompanhamento**: central de notificações (sino e faixa de manutenção), instituições acompanhadas
  classificadas pela equipe, questionários com histórico de alterações e barra superior com pesquisa de telas e unidades.
- **Segurança e LGPD**: perfis de acesso por tela e ação, carteira de empresas por usuário, troca de senha no
  primeiro acesso, bloqueio após tentativas erradas (django-axes), registro de acessos com retenção de 12 meses,
  banco e cópia de segurança cifrados (SQLCipher).

## Tecnologias

| Camada | Stack |
|---|---|
| Backend | Python 3.12, Django 6, Django REST Framework, SQLite (WAL) ou SQLCipher |
| Frontend | Vue 3, Vite, Vue Router, ECharts |
| Robô | Playwright controlando um Google Chrome real |
| Documentos | ReportLab, PyMuPDF, openpyxl |
| Produção | Waitress, WhiteNoise, systemd e cron |

## Estrutura

```
backend/
  config/            settings, urls, administração
  core/              regras de negócio, models, views e API (/api/...)
    robo/            robô do navegador
    management/commands/   sincronizações e utilitários (veja abaixo)
    templates/       HTML do relatório de adoção (vira PDF)
  certificacao/      certificados e declarações de curso em PDF
    dados/           cursos.json e layouts de exemplo
frontend/            interface em Vue (src/views = telas, src/components = peças reutilizáveis)
agendamento/         crontab e script da rotina diária
deploy/              exemplo de serviço systemd
```

## Rodando com os dados fictícios

Precisa de Python 3.12+ e Node 20+ (Google Chrome só se for usar o robô ou o PDF do relatório).

```bash
# Backend
cd backend
python3 -m venv venv
venv/bin/pip install -r requirements.txt
venv/bin/python manage.py migrate
venv/bin/python manage.py popular_dados_ficticios      # cria empresas, unidades, funcionários e movimentação de exemplo

# Frontend (em outro terminal)
cd frontend
npm install
npm run dev                                            # http://localhost:5173
```

Em outro terminal, suba o Django: `cd backend && venv/bin/python manage.py runserver` (porta 8000; o Vite repassa `/api` e `/admin`).
Se as portas 8000 ou 5173 já estiverem ocupadas, use outras: `runserver 127.0.0.1:8100` e
`BACK_URL=http://127.0.0.1:8100 VITE_PORT=5174 npm run dev` (a porta 5174 já está liberada para o CSRF em desenvolvimento).

Usuários de demonstração criados pelo comando:

| Usuário | Senha | Acesso |
|---|---|---|
| `demo` | `demo12345` | Administrador, todas as empresas |
| `cliente` | `cliente12345` | Cliente, só a empresa "Hospital Vida Plena" |

A demonstração cobre todas as telas: cadastro de funcionários (Vidas ativas e Convocação), exames in company, envio da
convocação, contatos, implantação e chamados do suporte, usuários do SOC, ficha de homologação e certificação. Telas que
pedem uma escolha antes de mostrar dados (Envio às unidades, Exames in company, Ficha da unidade) funcionam melhor com
"Hospital Santa Aurora" ou "Associação Beta". Para a Conciliação de vidas, use a planilha em
`exemplos/planilha-contabilidade-exemplo.xlsx`.

Os dados têm níveis de uso diferentes de propósito: uma empresa quase toda ATIVA, outras em ATENÇÃO e uma quase
parada, para o painel mostrar todas as situações. Para recriar do zero: `popular_dados_ficticios --limpar`.

## Usando com um ERP de verdade

1. Copie `backend/env.exemplo` para `backend/.env` e preencha (o arquivo `.env` nunca vai para o Git). As variáveis do
   Asana são opcionais: sem o token, a agenda funciona e só o envio dos cartões fica desligado. Os testes automáticos
   nunca usam o token.
2. Na Administração (`/admin/`), cadastre cada Exporta Dados em **Módulos** (nome, código, chave de acesso e os nomes dos
   parâmetros de empresa e de período).
3. Rode a primeira sincronização: `venv/bin/python manage.py sincronizar_tudo`.
4. Agende a rotina com `agendamento/crontab.txt`.

### Comandos principais (`manage.py`)

| Comando | O que faz |
|---|---|
| `popular_dados_ficticios` | Gera os dados de demonstração |
| `sincronizar_tudo` | Rotina diária completa, chamando os comandos abaixo em sequência |
| `sincronizar_fotos` | Cadastros que só mostram o estado atual, guardando cada mudança como nova versão |
| `sincronizar_registros` | Registros com data própria (fichas, exames, EPI, atestados, treinamentos...), sem duplicar |
| `sincronizar_convocacao` | Exames exigidos de cada funcionário e quando refazer |
| `robo_soc` | Robô do navegador para relatórios sem API |
| `copia_de_seguranca` | Cópia do banco e dos anexos, protegida por chave |
| `limpar_registro_acessos` | Remove do registro de acessos o que passou de 12 meses |

## Testes

```bash
cd backend && venv/bin/python manage.py test core certificacao
```

## Observações sobre esta versão pública

- Marcas, logos, nomes de clientes, CNPJs, e-mails e a planilha de contatos foram removidos ou substituídos por
  valores de exemplo. Os layouts de certificado em `backend/certificacao/dados/layouts/` são modelos genéricos.
- O código fala com o ERP pela API "Exporta Dados" e por um robô; sem credenciais, use apenas os dados fictícios.
- A demonstração popula as tabelas de movimentação (exames, EPI, atestados, treinamentos, questionários, vacinação,
  estoque, convocação e contagem de vidas). Telas que dependem de cadastros lidos direto do ERP (como Usuários do SOC)
  podem aparecer vazias.
- Os nomes de tabelas e telas estão em português porque o sistema foi feito para uma equipe brasileira.
