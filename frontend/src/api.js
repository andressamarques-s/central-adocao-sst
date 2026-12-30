// Chamadas ao Django. A sessão vai no cookie; nos POST o Django exige o token CSRF do cookie "csrftoken".

function cookie(nome) {
  const item = document.cookie.split('; ').find((c) => c.startsWith(nome + '='))
  return item ? decodeURIComponent(item.split('=')[1]) : ''
}

export class NaoAutenticado extends Error {}

// O login dura no máximo um dia: com a tela já aberta, a primeira recusa por login vencido leva para a entrada
async function irParaEntrarSeVenceu() {
  if (window.location.pathname === '/entrar') return
  const atual = await fetch('/api/sessao/', { credentials: 'same-origin' }).then((r) => r.json()).catch(() => null)
  if (atual?.autenticado === false) {
    window.location.assign('/entrar?voltar=' + encodeURIComponent(window.location.pathname + window.location.search))
  }
}

// 401/403: sessão vencida ou tela bloqueada. Já uma ação não liberada (core/acesso.py) só mostra a mensagem
async function conferirAcesso(resposta) {
  if (resposta.status !== 401 && resposta.status !== 403) return
  const dados = await resposta.clone().json().catch(() => ({}))
  if (!dados.sem_permissao) {
    await irParaEntrarSeVenceu()
    throw new NaoAutenticado()
  }
  const erro = new Error(dados.erro)
  erro.status = resposta.status
  throw erro
}

async function chamar(caminho, opcoes = {}) {
  const resposta = await fetch('/api/' + caminho, {
    credentials: 'same-origin',
    ...opcoes,
    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': cookie('csrftoken'), ...(opcoes.headers || {}) },
  })
  await conferirAcesso(resposta)
  const dados = await resposta.json().catch(() => ({}))
  // 423 = a Administração redefiniu a senha com a pessoa já dentro: vai para a troca (core/troca_senha.py)
  if (resposta.status === 423 && window.location.pathname !== '/trocar-senha') window.location.assign('/trocar-senha')
  if (!resposta.ok) {
    // `dados` e `status` seguem no erro: os contatos usam o 409 com avisos/similares (ex.: troca de e-mail)
    const erro = new Error(dados.erro || dados.detail || `Erro ${resposta.status}`)
    erro.status = resposta.status
    erro.dados = dados
    throw erro
  }
  return dados
}

// Envio de formulário com arquivo (multipart): o navegador define o Content-Type com o separador
async function enviarForm(caminho, form, opcoes = {}) {
  const resposta = await fetch('/api/' + caminho, {
    method: 'POST', credentials: 'same-origin', body: form, ...opcoes,
    headers: { 'X-CSRFToken': cookie('csrftoken') },
  })
  await conferirAcesso(resposta)
  if (!resposta.ok) {
    const dados = await resposta.json().catch(() => ({}))
    throw new Error(dados.erro || dados.detail || `Erro ${resposta.status}`)
  }
  return resposta
}

// Arquivo gerado pelo servidor (PDF ou ZIP) e o nome sugerido no Content-Disposition
async function enviarFormArquivo(caminho, form) {
  const resposta = await enviarForm(caminho, form)
  const cabecalho = resposta.headers.get('Content-Disposition') || ''
  const codificado = cabecalho.match(/filename\*=utf-8''([^;]+)/i)?.[1]
  const nome = codificado ? decodeURIComponent(codificado) : cabecalho.match(/filename="([^"]+)"/)?.[1] || 'documento.pdf'
  const aviso = resposta.headers.get('X-Aviso')
  return { arquivo: await resposta.blob(), nome, aviso: aviso ? decodeURIComponent(aviso) : '' }
}

export function salvarArquivo({ arquivo, nome }) {
  const link = document.createElement('a')
  link.href = URL.createObjectURL(arquivo)
  link.download = nome
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 10000)
}

// Filtros da presença em treinamento na URL: listas separadas por "|" (nome de unidade pode ter vírgula)
function filtrosPresenca(f = {}, extra = {}) {
  const busca = new URLSearchParams()
  for (const chave of ['uniao', 'inicio', 'fim', 'busca']) if (f[chave]) busca.set(chave, f[chave])
  for (const chave of ['campos', 'unidades', 'treinamentos', 'profissionais']) if (f[chave]?.length) busca.set(chave, f[chave].join('|'))
  for (const [chave, valor] of Object.entries(extra)) busca.set(chave, valor)
  return busca.toString()
}

function periodo(params) {
  const busca = new URLSearchParams()
  if (params.inicio) busca.set('inicio', params.inicio)
  if (params.fim) busca.set('fim', params.fim)
  const texto = busca.toString()
  return texto ? '?' + texto : ''
}

export const api = {
  sessao: () => chamar('sessao/'),
  atualizacao: () => chamar('atualizacao/'),
  pesquisar: (q) => chamar('pesquisa/?' + new URLSearchParams({ q })),
  enviarFoto: async (arquivo) => {
    const form = new FormData()
    form.append('foto', arquivo)
    return (await enviarForm('foto/', form)).json()
  },
  removerFoto: () => chamar('foto/', { method: 'DELETE' }),
  notificacoes: () => chamar('notificacoes/'),
  enviarAviso: (dados) => chamar('notificacoes/', { method: 'POST', body: JSON.stringify(dados) }),
  marcarAvisosLidos: (chaves) => chamar('notificacoes/lidas/', { method: 'POST', body: JSON.stringify({ chaves }) }),
  retirarAviso: (id) => chamar(`notificacoes/${id}/`, { method: 'DELETE' }),
  entrar: (usuario, senha) => chamar('login/', { method: 'POST', body: JSON.stringify({ usuario, senha }) }),
  sair: () => chamar('logout/', { method: 'POST' }),
  trocarSenha: (novaSenha, confirmacao) => chamar('trocar-senha/', { method: 'POST', body: JSON.stringify({ nova_senha: novaSenha, confirmacao }) }),
  inicio: () => chamar('inicio/'),
  // semCarteira: lista completa, para as telas em que "Minha carteira" não se aplica
  empresas: ({ semCarteira } = {}) => chamar('empresas/' + (semCarteira ? '?carteira=nao' : '')),
  exames: ({ inicio, fim, empresa, unidade }) =>
    chamar('exames/?' + new URLSearchParams({ inicio, fim, ...(empresa ? { empresa } : {}), ...(unidade ? { unidade } : {}) })),
  urlPendenciasExcel: ({ inicio, fim, empresa, unidade, pendencia }) => '/api/exames/pendencias/exportar/?' + new URLSearchParams({
    inicio, fim, ...(empresa ? { empresa } : {}), ...(unidade ? { unidade } : {}), ...(pendencia ? { pendencia } : {}) }),
  epi: ({ inicio, fim, empresa, unidade }) =>
    chamar('epi/?' + new URLSearchParams({ inicio, fim, empresa, ...(unidade ? { unidade } : {}) })),
  atestados: ({ inicio, fim, empresa, unidade }) =>
    chamar('atestados/?' + new URLSearchParams({ inicio, fim, ...(empresa ? { empresa } : {}), ...(unidade ? { unidade } : {}) })),
  treinamentos: ({ inicio, fim, empresa, unidade }) =>
    chamar('treinamentos/?' + new URLSearchParams({ inicio, fim, ...(empresa ? { empresa } : {}), ...(unidade ? { unidade } : {}) })),
  questionarios: ({ inicio, fim, empresa, unidade }) =>
    chamar('questionarios/?' + new URLSearchParams({ inicio, fim, ...(empresa ? { empresa } : {}), ...(unidade ? { unidade } : {}) })),
  urlQuestionariosExcel: ({ inicio, fim, empresa, unidade, situacao, busca, colunas }) => '/api/questionarios/exportar/?' + new URLSearchParams({
    inicio, fim, ...(empresa ? { empresa } : {}), ...(unidade ? { unidade } : {}), ...(situacao ? { situacao } : {}),
    ...(busca ? { busca } : {}), ...colunas }),
  relatorio: ({ inicio, fim, empresas }) => chamar('relatorio/?' + new URLSearchParams({ inicio, fim, empresas: empresas.join(',') })),
    relatorioUnidades: (empresa) => chamar('relatorio/unidades/?' + new URLSearchParams({ empresa })),
  urlRelatorioPdf: ({ inicio, fim, empresas, unidades }) => '/api/relatorio/pdf/?' + new URLSearchParams({ inicio, fim, empresas: empresas.join(','), ...(unidades?.length ? { unidades: unidades.join(',') } : {}) }),
  // O relatório vem pronto em HTML (o mesmo que vira PDF)
  relatorioHtml: async ({ inicio, fim, empresas, unidades }) => {
    const resposta = await fetch('/api/relatorio/html/?' + new URLSearchParams({ inicio, fim, empresas: empresas.join(','), ...(unidades?.length ? { unidades: unidades.join(',') } : {}) }),
      { credentials: 'same-origin' })
    await conferirAcesso(resposta)
    if (!resposta.ok) {
      const dados = await resposta.json().catch(() => ({}))
      throw new Error(dados.erro || dados.detail || `Erro ${resposta.status}`)
    }
    return resposta.text()
  },
  // Presença em treinamento (planilha do Suporte). filtros = {uniao, campos[], unidades[], treinamentos[], profissionais[], inicio, fim, busca}
  presencaOpcoes: () => chamar('presenca/opcoes/'),
  presencaSincronizar: () => chamar('presenca/sincronizar/', { method: 'POST' }),
  // tudo: a tabela vem inteira, para a tela filtrar por coluna e paginar sozinha
  // selecao: o que foi clicado nos gráficos do Painel (sel_inicio, sel_fim, sel_treinamento, sel_unidade, sel_area, sel_tipo)
  presencaSemTreinoHtml: async (filtros) => {
    const resposta = await fetch('/api/presenca/sem-treinamento/html/?' + filtrosPresenca(filtros), { credentials: 'same-origin' })
    await conferirAcesso(resposta)
    if (!resposta.ok) {
      const dados = await resposta.json().catch(() => ({}))
      throw new Error(dados.erro || dados.detail || `Erro ${resposta.status}`)
    }
    return resposta.text()
  },
  presencaSemTreinoPdf: (filtros, selecao = {}) => baixarPdf('presenca/sem-treinamento/pdf/?' + filtrosPresenca(filtros, selecao)),
  presencaSemTreinoExcel: (filtros, selecao = {}) => baixarPdf('presenca/sem-treinamento/excel/?' + filtrosPresenca(filtros, selecao)),
  presencaPainel: (filtros, pagina = 1, tudo = false, selecao = {}) => chamar('presenca/painel/?' + filtrosPresenca(filtros, { pagina, ...(tudo ? { tudo: 1 } : {}), ...selecao })),
  presencaRelatorioHtml: async (filtros) => {
    const resposta = await fetch('/api/presenca/relatorio/?' + filtrosPresenca(filtros), { credentials: 'same-origin' })
    await conferirAcesso(resposta)
    if (!resposta.ok) {
      const dados = await resposta.json().catch(() => ({}))
      throw new Error(dados.erro || dados.detail || `Erro ${resposta.status}`)
    }
    return resposta.text()
  },
  presencaPdf: (filtros, { todos } = {}) => baixarPdf('presenca/relatorio/pdf/?' + filtrosPresenca(filtros, todos ? { todos: 1 } : {})),
  presencaEmailPadrao: (filtros) => chamar('presenca/email/?' + filtrosPresenca(filtros)),
  presencaEnviarEmail: (dados) => chamar('presenca/email/', { method: 'POST', body: JSON.stringify(dados) }),
  presencaFiltrosSalvos: () => chamar('presenca/filtros/'),
  salvarFiltroPresenca: (nome, filtros) => chamar('presenca/filtros/', { method: 'POST', body: JSON.stringify({ nome, filtros }) }),
  excluirFiltroPresenca: (nome) => chamar('presenca/filtros/?' + new URLSearchParams({ nome }), { method: 'DELETE' }),
  configurarEmpresa: (codigo, dados) =>
    chamar(`empresas/${encodeURIComponent(codigo)}/configuracao/`, { method: 'PATCH', body: JSON.stringify(dados) }),
  convocacao: (codigo, { inicio, fim }) => chamar(`convocacao/${encodeURIComponent(codigo)}/?` + new URLSearchParams({ inicio, fim })),
  convocacaoTodas: ({ inicio, fim }) => chamar('convocacao/?' + new URLSearchParams({ inicio, fim })),
  historicoAjustes: (empresa, funcionario, exame) => chamar('convocacao/ajustes/?' + new URLSearchParams({ empresa, funcionario, exame })),
  ajustarConvocacao: (dados) => chamar('convocacao/ajustes/', { method: 'POST', body: JSON.stringify(dados) }),
  desfazerAjuste: (id) => chamar(`convocacao/ajustes/${id}/`, { method: 'DELETE' }),
  envioConvocacao: ({ empresa, unidades, mes }) =>
    chamar('envio-convocacao/?' + new URLSearchParams({ ...(empresa ? { empresa } : {}), ...(unidades?.length ? { unidades: unidades.join(',') } : {}), ...(mes ? { mes } : {}) })),
  vincularEmail: (dados) => chamar('envio-convocacao/contatos/', { method: 'POST', body: JSON.stringify(dados) }),
  desvincularEmail: (id) => chamar(`envio-convocacao/contatos/${id}/`, { method: 'DELETE' }),
  enviarConvocacao: (dados) => chamar('envio-convocacao/enviar/', { method: 'POST', body: JSON.stringify(dados) }),
  // Exames in company
  inCompany: (filtros) => chamar('in-company/?' + novaBusca(filtros)),
  prestadores: () => chamar('in-company/prestadores/'),
  unidadesInCompany: (empresa, inicio, fim) => chamar('in-company/unidades/?' + novaBusca({ empresa, inicio, fim })),
  painelInCompany: (filtros) => chamar('in-company/painel/?' + novaBusca(filtros)),
  atendimentosInCompany: (filtros) => chamar('in-company/atendimentos/?' + novaBusca(filtros)),
  marcarInCompany: (dados) => chamar('in-company/atendimentos/', { method: 'POST', body: JSON.stringify(dados) }),
  sincronizarInCompany: (dados) => chamar('in-company/sincronizar/', { method: 'POST', body: JSON.stringify(dados) }),
  cancelarInCompany: (id) => chamar(`in-company/atendimentos/${id}/`, { method: 'DELETE' }),
  pdfInCompany: (tipo, filtros) => baixarPdf(`in-company/${tipo}/?` + novaBusca(filtros)),
  // PDF da prévia (o mesmo do anexo): baixado aqui para o erro aparecer na tela em vez de abrir um JSON
  pdfConvocacao: async ({ empresa, unidade, mes }) => {
    const resposta = await fetch('/api/envio-convocacao/pdf/?' + new URLSearchParams({ empresa, unidade, mes }), { credentials: 'same-origin' })
    await conferirAcesso(resposta)
    if (!resposta.ok) {
      const dados = await resposta.json().catch(() => ({}))
      throw new Error(dados.erro || dados.detail || `Erro ${resposta.status}`)
    }
    const nome = (resposta.headers.get('Content-Disposition') || '').match(/filename="([^"]+)"/)?.[1] || 'convocacao.pdf'
    return { arquivo: await resposta.blob(), nome }
  },
  implantacao: ({ empresa, unidade, responsavel, mostrar }) =>
    chamar('implantacao/?' + new URLSearchParams({ ...(empresa ? { empresa } : {}), ...(unidade ? { unidade } : {}),
      ...(responsavel ? { responsavel } : {}), ...(mostrar ? { mostrar } : {}) })),
  chamados: ({ inicio, fim, empresa, demanda }) =>
    chamar('suporte/chamados/?' + new URLSearchParams({ inicio, fim, ...(empresa ? { empresa } : {}), ...(demanda ? { demanda } : {}) })),
  correspondencias: () => chamar('suporte/correspondencias/'),
  definirCorrespondencia: (dados) => chamar('suporte/correspondencias/', { method: 'POST', body: JSON.stringify(dados) }),
  // Certificação Geral
  cursosCertificacao: () => chamar('certificacao/cursos/'),
  criarCurso: (dados) => chamar('certificacao/cursos/', { method: 'POST', body: JSON.stringify(dados) }),
  editarCurso: (chave, dados) => chamar(`certificacao/cursos/${encodeURIComponent(chave)}/`, { method: 'PATCH', body: JSON.stringify(dados) }),
  excluirCurso: (chave) => chamar(`certificacao/cursos/${encodeURIComponent(chave)}/`, { method: 'DELETE' }),
  anexarLayout: (chave, form) => enviarForm(`certificacao/cursos/${encodeURIComponent(chave)}/layouts/`, form),
  // Modelos de declaração do curso (PDF + texto): um curso pode ter vários, um por assinatura. did vazio = criar.
  salvarModeloDeclaracao: async (chave, did, form) =>
    (await enviarForm(`certificacao/cursos/${encodeURIComponent(chave)}/declaracoes/${did ? encodeURIComponent(did) + '/' : ''}`, form)).json(),
  excluirModeloDeclaracao: (chave, did) =>
    chamar(`certificacao/cursos/${encodeURIComponent(chave)}/declaracoes/${encodeURIComponent(did)}/`, { method: 'DELETE' }),
  urlPreviaDeclaracao: (chave, did) => `/api/certificacao/cursos/${encodeURIComponent(chave)}/declaracoes/${encodeURIComponent(did)}/previa/`,
  excluirLayout: (chave, id) => chamar(`certificacao/cursos/${encodeURIComponent(chave)}/layouts/${encodeURIComponent(id)}/`, { method: 'DELETE' }),
  urlPreviaLayout: (chave, id) => `/api/certificacao/cursos/${encodeURIComponent(chave)}/layouts/${encodeURIComponent(id)}/previa/`,
  emitirCertificado: (form) => enviarFormArquivo('certificacao/emitir/', form),
  emitirDeclaracao: (form) => enviarFormArquivo('certificacao/declaracao/', form),
  descartarDuplicidade: (dados) => chamar('duplicidades/descartar/', { method: 'POST', body: JSON.stringify(dados) }),
  vidas: ({ inicio, fim, empresa, unidade, situacoes }) =>
    chamar('vidas/?' + new URLSearchParams({ inicio, fim, ...(empresa ? { empresa } : {}), ...(unidade ? { unidade } : {}),
      ...(situacoes ? { situacoes: situacoes.join(',') } : {}) })),
  urlVidasExcel: ({ empresa, unidade, situacoes, cpf }) => '/api/vidas/exportar/?' + new URLSearchParams({
    ...(empresa ? { empresa } : {}), ...(unidade ? { unidade } : {}), ...(situacoes ? { situacoes: situacoes.join(',') } : {}),
    cpf: cpf ? '1' : '0' }),
  urlVidasCompetencia: ({ mes, empresa, unidade }) => '/api/vidas/competencia/?' + new URLSearchParams({
    mes, ...(empresa ? { empresa } : {}), ...(unidade ? { unidade } : {}) }),
  // Conciliação SOC x Contabilidade: a planilha vai a cada análise (não fica guardada)
  conciliarVidas: async (form, { mes, situacoes, excluir = [] }) =>
    (await enviarForm('vidas/conciliacao/?' + new URLSearchParams({ mes, situacoes: situacoes.join(','), excluir: excluir.join(',') }), form)).json(),
  baixarConciliacao: (form, { mes, metodo, situacoes, excluir = [], formato = "zip" }) =>
    enviarFormArquivo('vidas/conciliacao/?' + new URLSearchParams({ formato, mes, metodo, situacoes: situacoes.join(','), excluir: excluir.join(',') }), form),
  // Comparativo de competências: a planilha é a da competência A; nada fica guardado
  compararCompetencias: async (form, { a, b, excluir = [] }) =>
    (await enviarForm('vidas/comparativo/?' + new URLSearchParams({ a, b, excluir: excluir.join(',') }), form)).json(),
  baixarComparativo: (form, { a, b, excluir = [] }) =>
    enviarFormArquivo('vidas/comparativo/?' + new URLSearchParams({ formato: 'excel', a, b, excluir: excluir.join(',') }), form),
  // E-mails da Conciliação às unidades: quem pode enviar (caixas com chave), e-mails ligados às unidades e o envio (com a planilha de novo)
  emailConciliacao: (empresa) => chamar('vidas/conciliacao/email/' + (empresa ? '?' + new URLSearchParams({ empresa }) : '')),
  ligarEmailConciliacao: (dados) => chamar('vidas/conciliacao/email/contatos/', { method: 'POST', body: JSON.stringify(dados) }),
  desligarEmailConciliacao: (id) => chamar(`vidas/conciliacao/email/contatos/${id}/`, { method: 'DELETE' }),
  enviarEmailConciliacao: async (form, { mes, metodo, situacoes, excluir = [] }) =>
    (await enviarForm('vidas/conciliacao/email/enviar/?' + new URLSearchParams({ mes, metodo, situacoes: situacoes.join(','), excluir: excluir.join(',') }), form)).json(),
  // Treinamentos e ficha de homologação da unidade
  homOpcoes: () => chamar('homologacao/opcoes/'),
  homUnidades: (empresa) => chamar('homologacao/unidades/?' + new URLSearchParams({ empresa })),
  homRegistrar: (filtros) => chamar('homologacao/registrar/?' + novaBusca(filtros)),
  homSalvarTreinamento: (dados) => chamar('homologacao/registrar/', { method: 'POST', body: JSON.stringify(dados) }),
  homDispensas: (filtros) => chamar('homologacao/dispensas/?' + novaBusca(filtros)),
  homSalvarDispensas: (dados) => chamar('homologacao/dispensas/', { method: 'POST', body: JSON.stringify(dados) }),
  homDesfazerDispensa: (id) => chamar(`homologacao/dispensas/${id}/`, { method: 'DELETE' }),
  homPainel: (filtros) => chamar('homologacao/painel/?' + novaBusca(filtros)),
  homPainelGraficos: () => chamar('homologacao/painel/graficos/'),
  homPainelUnidades: async () => {
    const resposta = await fetch('/api/homologacao/painel/unidades/', { credentials: 'same-origin' })
    await conferirAcesso(resposta)
    if (!resposta.ok) {
      const dados = await resposta.json().catch(() => ({}))
      throw new Error(dados.erro || dados.detail || `Erro ${resposta.status}`)
    }
    const nome = (resposta.headers.get('Content-Disposition') || '').match(/filename="([^"]+)"/)?.[1] || 'unidades.xlsx'
    return { arquivo: await resposta.blob(), nome }
  },
  homSalvarGrafico: (chave, config) => chamar('homologacao/painel/graficos/', { method: 'POST', body: JSON.stringify({ chave, config }) }),
  homRestaurarGrafico: (chave) => chamar('homologacao/painel/graficos/?' + new URLSearchParams({ chave }), { method: 'DELETE' }),
  homPrevisoes: (filtros) => chamar('homologacao/previsoes/?' + novaBusca(filtros)),
  homSalvarPrevisoes: (dados) => chamar('homologacao/previsoes/', { method: 'POST', body: JSON.stringify(dados) }),
  homCancelarPrevisao: (id) => chamar(`homologacao/previsoes/${id}/`, { method: 'DELETE' }),
  homAgenda: (mes) => chamar('homologacao/agenda/?' + novaBusca({ mes })),
  homEnviarAsana: (dados) => chamar('homologacao/agenda/asana/', { method: 'POST', body: JSON.stringify(dados) }),
  homConfirmarData: (previsoes, confirmar) => chamar('homologacao/agenda/confirmar/', { method: 'POST', body: JSON.stringify({ previsoes, confirmar }) }),
  homReagendar: (dados) => chamar('homologacao/agenda/reagendar/', { method: 'POST', body: JSON.stringify(dados) }),
  homAnexarComprovante: async (arquivo, registros) => {
    const form = new FormData()
    form.append('arquivo', arquivo)
    form.append('registros', registros.join(','))
    return (await enviarForm('homologacao/comprovantes/', form)).json()
  },
  homRetirarComprovante: (id) => chamar(`homologacao/comprovantes/${id}/retirar/`, { method: 'POST' }),
  urlHomComprovante: (id) => `/api/homologacao/comprovantes/${id}/`,
  riscos: () => chamar('riscos/'),
  riscosPlanilha: (unidades) => {
    const form = new FormData()
    form.append('unidades', unidades.join(','))
    return enviarFormArquivo('riscos/planilha/', form)
  },
  homClinicas: () => chamar('homologacao/clinicas/'),
  homSalvarClinica: (dados) => chamar('homologacao/clinicas/', { method: 'POST', body: JSON.stringify(dados) }),
  homClinicasTreinadas: () => chamar('homologacao/clinicas/registros/'),
  homCancelarClinica: (id) => chamar(`homologacao/clinicas/${id}/`, { method: 'DELETE' }),
  homAnexarClinica: async (id, arquivo) => {
    const form = new FormData()
    form.append('arquivo', arquivo)
    await enviarForm(`homologacao/clinicas/${id}/comprovante/`, form)
  },
  urlHomClinica: (id) => `/api/homologacao/clinicas/${id}/arquivo/`,
  homTreinamentos: (filtros) => chamar('homologacao/treinamentos/?' + novaBusca(filtros)),
  homCancelarTreinamento: (id) => chamar(`homologacao/treinamentos/${id}/`, { method: 'DELETE' }),
  homFicha: (empresa, unidade, ano) => chamar('homologacao/ficha/?' + new URLSearchParams({ empresa, unidade, ...(ano ? { ano } : {}) })),
  homPasso: (dados) => chamar('homologacao/passos/', { method: 'POST', body: JSON.stringify(dados) }),
  homDesmarcarPasso: (id) => chamar(`homologacao/passos/${id}/`, { method: 'DELETE' }),
  homRegistro: async (form) => (await enviarForm('homologacao/registros/', form)).json(),
  homCancelarRegistro: (id) => chamar(`homologacao/registros/${id}/`, { method: 'DELETE' }),
  urlHomAnexo: (id) => `/api/homologacao/anexos/${id}/`,
  // Gestão de questionários (só a equipe)
  gqLista: (filtros) => chamar('gestao-questionarios/?' + novaBusca(filtros)),
  gqSalvar: (empresa, codigo, dados) =>
    chamar(`gestao-questionarios/${encodeURIComponent(empresa)}/${encodeURIComponent(codigo)}/`, { method: 'PUT', body: JSON.stringify(dados) }),
  gqRegistrar: async (empresa, codigo, form) =>
    (await enviarForm(`gestao-questionarios/${encodeURIComponent(empresa)}/${encodeURIComponent(codigo)}/registros/`, form)).json(),
  gqCorrigir: async (id, form) => (await enviarForm(`gestao-questionarios/registros/${id}/`, form, { method: 'PUT' })).json(),
  gqApagar: (id) => chamar(`gestao-questionarios/registros/${id}/`, { method: 'DELETE' }),
  urlGqAnexo: (id) => `/api/gestao-questionarios/anexos/${id}/`,
  acessos: (filtros) => chamar('acessos/?' + new URLSearchParams(Object.fromEntries(Object.entries(filtros).filter(([, v]) => v)))),
  urlAcessosExcel: (filtros) => '/api/acessos/exportar/?' + new URLSearchParams(Object.fromEntries(Object.entries(filtros).filter(([k, v]) => v && k !== 'pagina'))),
  usuariosSoc: (dias) =>chamar('usuarios-soc/?' + new URLSearchParams({ dias })),
  urlUsuariosSocExcel: (dias) => '/api/usuarios-soc/exportar/?' + new URLSearchParams({ dias }),
  // Cadastro de contatos das unidades (sem DELETE: contato só se inativa)
  contatos: (filtros) => chamar('contatos/?' + new URLSearchParams(filtros)),
  contato: (id) => chamar(`contatos/pessoas/${id}/`),
  contatosOpcoes: () => chamar('contatos/opcoes/'),
  incluirContato: (dados) => chamar('contatos/', { method: 'POST', body: JSON.stringify(dados) }),
  atualizarContato: (id, dados) => chamar(`contatos/pessoas/${id}/`, { method: 'PATCH', body: JSON.stringify(dados) }),
  statusContato: (id, acao, versao) => chamar(`contatos/pessoas/${id}/${acao}/`, { method: 'POST', body: JSON.stringify({ versao }) }),
  adicionarUnidadeContato: (id, dados) => chamar(`contatos/pessoas/${id}/vinculos/`, { method: 'POST', body: JSON.stringify(dados) }),
  atualizarVinculo: (id, dados) => chamar(`contatos/vinculos/${id}/`, { method: 'PATCH', body: JSON.stringify(dados) }),
  desfazerContato: (logId) => chamar(`contatos/historico/${logId}/desfazer/`, { method: 'POST' }),
  criarCatalogoContato: (dados) => chamar('contatos/catalogo/', { method: 'POST', body: JSON.stringify(dados) }),
  urlContatosExportar: (filtros) => '/api/contatos/exportar/?' + new URLSearchParams(filtros),
  urlContatosModelo: '/api/contatos/modelo/',
  importarContatos: async (form) => (await enviarForm('contatos/importar/', form)).json(),
  confirmarImportacaoContatos: (id, dados = {}) => chamar(`contatos/importar/${id}/confirmar/`, { method: 'POST', body: JSON.stringify(dados) }),
  painel: (params) => chamar('adocao/' + periodo(params)),
  empresa: (codigo, params) => chamar(`adocao/${encodeURIComponent(codigo)}/` + periodo(params)),
  unidades: (codigo, params) => chamar(`adocao/${encodeURIComponent(codigo)}/unidades/` + periodo(params)),
  unidade: (codigo, unidade, params) =>
    chamar(`adocao/${encodeURIComponent(codigo)}/unidades/${encodeURIComponent(unidade)}/` + periodo(params)),
}

// Link direto do arquivo (o navegador baixa com o cookie de sessão)
export function urlExportacao(codigo, { inicio, fim, formato, unidade, situacao }) {
  const busca = new URLSearchParams({ formato, inicio, fim })
  if (unidade) busca.set('unidade', unidade)
  if (situacao) busca.set('situacao', situacao)
  return `/api/convocacao/${encodeURIComponent(codigo)}/exportar/?${busca}`
}

// Um único arquivo com a convocação de várias empresas (vazio = todas as do usuário)
export function urlExportacaoVarias(codigos, { inicio, fim, formato, unidade, situacao }) {
  const busca = new URLSearchParams({ formato, inicio, fim })
  if (codigos?.length) busca.set('empresas', codigos.join(','))
  if (unidade) busca.set('unidade', unidade)
  if (situacao) busca.set('situacao', situacao)
  return `/api/convocacao/exportar/?${busca}`
}

// Só os filtros preenchidos viram parâmetros da busca
function novaBusca(filtros) {
  return new URLSearchParams(Object.entries(filtros || {}).filter(([, v]) => v !== undefined && v !== null && v !== ''))
}

// PDF baixado aqui (e não por link) para o erro aparecer na tela em vez de abrir um JSON
async function baixarPdf(caminho) {
  const resposta = await fetch('/api/' + caminho, { credentials: 'same-origin' })
  await conferirAcesso(resposta)
  if (!resposta.ok) {
    const dados = await resposta.json().catch(() => ({}))
    throw new Error(dados.erro || dados.detail || `Erro ${resposta.status}`)
  }
  const cabecalho = resposta.headers.get('Content-Disposition') || ''
  const codificado = cabecalho.match(/filename\*=utf-8''([^;]+)/i)?.[1]   // nome com acento vem assim
  const nome = codificado ? decodeURIComponent(codificado) : cabecalho.match(/filename="([^"]+)"/)?.[1] || 'relatorio.pdf'
  return { arquivo: await resposta.blob(), nome }
}