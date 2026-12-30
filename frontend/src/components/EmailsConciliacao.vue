<script setup>
// E-mails da Conciliação para RH/DP, por empresa: copiar o texto ou enviar pelo sistema (planilha anexa, com CPF).
// Só envia quem tem chave (caixa de e-mail configurada no servidor); o e-mail do perfil entra como sugestão.
// Listas: 1 = vidas sem retorno (divergências), 2 = exame avulso (grupos a e b), 3 = inativados que fizeram exame na competência.
import { computed, ref, watch } from 'vue'
import { api } from '../api.js'
import { dataBr } from '../periodo.js'
import { pode, sessao } from '../sessao.js'
import Autocompletar from './Autocompletar.vue'
import ProgressoRelatorio from './ProgressoRelatorio.vue'

const props = defineProps({
  resultado: { type: Object, required: true },   // método escolhido: avisar, avulso, inativados_exame
  competencia: { type: String, required: true },  // AAAA-MM
  janela: { type: Object, default: null },        // { inicio, fim } do SOC
  arquivo: { type: Object, default: null },       // a planilha da análise (o servidor refaz a análise para montar o anexo)
  metodo: { type: String, default: 'cadastro' },
  situacoes: { type: Array, default: () => [] },
  excluidas: { type: Array, default: () => [] },
})
const emit = defineEmits(['fechar'])

const PRAZO_DIAS = 30
const EMAILS = [
  { id: 1, rotulo: 'Vidas sem retorno' },
  { id: 2, rotulo: 'Exame avulso (fora da planilha)' },
  { id: 3, rotulo: 'Exame de inativados' },
]

const semAcento = (t) => (t || '').normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/\s+/g, ' ').trim().toLowerCase()
// Nome repetido não é divergência automática: o e-mail o cita num bloco à parte, para o RH confirmar se são pessoas diferentes ou cadastro duplicado
const repetido = (d) => /nome repetido/i.test(d.observacao || '')
const rotuloMes = computed(() => props.competencia.slice(5) + '/' + props.competencia.slice(0, 4))
const periodo = computed(() => (props.janela ? `${dataBr(props.janela.inicio)} a ${dataBr(props.janela.fim)}` : rotuloMes.value))

const empresaEscolhida = ref('')
const email = ref(1)
const modo = ref('empresa')       // 'empresa' = um e-mail da empresa inteira; 'unidade' = um e-mail para cada unidade
const copiado = ref('')
const unidadeVista = ref('')      // unidade cujo texto aparece na prévia (modo unidade)

const empresas = computed(() => {
  const contagem = new Map()
  for (const lista of [props.resultado.avisar, props.resultado.avulso, props.resultado.inativados_exame]) {
    for (const d of lista || []) contagem.set(d.empresa, (contagem.get(d.empresa) || 0) + 1)
  }
  return [...contagem.entries()].sort((a, b) => a[0].localeCompare(b[0], 'pt-BR')).map(([nome, n]) => ({ nome, n }))
})
watch(empresas, (lista) => { if (!lista.some((e) => e.nome === empresaEscolhida.value)) empresaEscolhida.value = lista[0]?.nome || '' }, { immediate: true })

const daEmpresa = (lista) => (lista || []).filter((d) => d.empresa === empresaEscolhida.value)
const semRetorno = computed(() => daEmpresa(props.resultado.avisar).filter((d) => !repetido(d) && !d.ja_inativa))
const jaInativas = computed(() => daEmpresa(props.resultado.avisar).filter((d) => !repetido(d) && d.ja_inativa))
const avulsoA = computed(() => daEmpresa(props.resultado.avulso).filter((d) => !repetido(d) && d.grupo === 'a'))
const avulsoB = computed(() => daEmpresa(props.resultado.avulso).filter((d) => !repetido(d) && d.grupo !== 'a'))
const inativadosExame = computed(() => daEmpresa(props.resultado.inativados_exame))
const repetidosSem = computed(() => daEmpresa(props.resultado.avisar).filter(repetido))
const repetidosAvulso = computed(() => daEmpresa(props.resultado.avulso).filter(repetido))
const comRepetido = computed(() => repetidosSem.value.length + repetidosAvulso.value.length)
const empresaCodigo = computed(() => {
  const d = [...(props.resultado.avisar || []), ...(props.resultado.avulso || []), ...(props.resultado.inativados_exame || [])].find((x) => x.empresa === empresaEscolhida.value)
  return d?.empresa_codigo || ''
})

// Cada pessoa deve estar em uma única lista: se aparecer em mais de uma, avisa
const repetidasEntreListas = computed(() => {
  const listas = { 'Vidas sem retorno': [...semRetorno.value, ...jaInativas.value], 'Exame avulso': [...avulsoA.value, ...avulsoB.value], 'Exame de inativados': inativadosExame.value }
  const onde = new Map()
  for (const [rotulo, itens] of Object.entries(listas)) {
    for (const d of itens) {
      const chave = semAcento(d.nome)
      onde.set(chave, { nome: d.nome, listas: new Set([...(onde.get(chave)?.listas || []), rotulo]) })
    }
  }
  return [...onde.values()].filter((p) => p.listas.size > 1).map((p) => `${p.nome} (${[...p.listas].join(' e ')})`)
})

function porUnidade(itens, linha) {
  const grupos = new Map()
  for (const d of itens) {
    const unidade = d.unidade || 'Sem unidade'
    if (!grupos.has(unidade)) grupos.set(unidade, [])
    grupos.get(unidade).push(d)
  }
  return [...grupos.entries()].sort((a, b) => a[0].localeCompare(b[0], 'pt-BR'))
    .map(([unidade, lista]) => `${unidade}:\n` + lista.sort((a, b) => a.nome.localeCompare(b.nome, 'pt-BR')).map((d) => `  - ${linha(d)}`).join('\n')).join('\n\n')
}
const linhaNome = (d) => d.nome
const linhaExame = (d) => `${d.nome} — ${d.tipo_exame_competencia}, em ${dataBr(d.exame_competencia)}`
// Nome repetido: quantos cadastros o SOC tem e quantos a Contabilidade informou (vem na observação da divergência)
const linhaRepetido = (base) => (d) => {
  const m = /(\d+) cadastros no SOC.*? e (\d+) na Contabilidade/.exec(d.observacao || '')
  return base(d) + (m ? ` (${m[1]} cadastros no SOC, ${m[2]} na Contabilidade)` : '')
}
const linhaInativado = (d) => `${d.nome} — inativado em ${d.inativacao ? dataBr(d.inativacao) : 'data não informada'}; exame ${d.tipo_exame_competencia}, em ${dataBr(d.exame_competencia)}`

const assinatura = 'Atenciosamente,'
const abertura = (empresa) => `Prezados,\n\nNa conciliação de vidas da competência ${rotuloMes.value} (período de ${periodo.value}) entre o SOC e a relação enviada pela Contabilidade, referente a ${empresa}:`

function blocoRepetidos(itens, linha) {
  return 'Os nomes abaixo aparecem em mais de um cadastro no SOC e a Contabilidade informou menos cadastros do que o SOC tem. '
    + 'Pode ser duas pessoas diferentes com o mesmo nome (homônimos) ou a mesma pessoa cadastrada duas vezes. '
    + `Pedimos que confirmem quais cadastros estão corretos:\n\n${porUnidade(itens, linhaRepetido(linha))}`
}

// Texto do e-mail `id` para um conjunto de pessoas (da empresa inteira ou de uma unidade); null se ninguém
function montar(id, empresa, g) {
  const intro = abertura(empresa)
  if (id === 1) {
    if (!g.semRetorno.length && !g.jaInativas.length && !g.repetidosSem.length) return null
    const blocos = []
    if (g.semRetorno.length) {
      blocos.push('Identificamos as pessoas abaixo ativas no SOC que não constam na relação da Contabilidade e não realizaram exame na competência:\n\n'
        + `${porUnidade(g.semRetorno, linhaNome)}\n\nSolicitamos retorno em até ${PRAZO_DIAS} dias a partir do recebimento desta mensagem. `
        + 'Sem retorno, as vidas serão inativadas no SOC.')
    }
    if (g.jaInativas.length) {
      blocos.push('As pessoas abaixo já estão inativas no SOC e não constam na relação da Contabilidade. Elas ainda entram nesta competência, '
        + `porque são cobradas as vidas ativas e as inativadas nos últimos 30 dias. Não é necessário retorno sobre elas:\n\n${porUnidade(g.jaInativas, linhaNome)}`)
    }
    if (g.repetidosSem.length) blocos.push(blocoRepetidos(g.repetidosSem, linhaNome))
    return { assunto: `Vidas sem retorno - ${empresa} - competência ${rotuloMes.value}`, corpo: `${intro}\n\n${blocos.join('\n\n')}\n\n${assinatura}` }
  }
  if (id === 2) {
    if (!g.avulsoA.length && !g.avulsoB.length && !g.repetidosAvulso.length) return null
    const blocos = []
    // 1ª fase: a cobrança do exame avulso fica para a 2ª fase; por ora quem fez exame e não consta na Contabilidade segue a regra das vidas sem retorno
    const comExame = [...g.avulsoA, ...g.avulsoB].filter((d) => !d.ja_inativa)
    const inativasComExame = [...g.avulsoA, ...g.avulsoB].filter((d) => d.ja_inativa)
    if (comExame.length) {
      blocos.push('Identificamos as pessoas abaixo ativas no SOC, com exame realizado na competência (tipo e data na lista), e que não constam na relação da Contabilidade:\n\n'
        + `${porUnidade(comExame, linhaExame)}\n\nSolicitamos retorno em até ${PRAZO_DIAS} dias a partir do recebimento desta mensagem. `
        + 'Sem retorno, as vidas serão inativadas no SOC.')
    }
    if (inativasComExame.length) {
      blocos.push('As pessoas abaixo realizaram exame na competência (tipo e data na lista), não constam na relação da Contabilidade e já estão inativas no SOC. '
        + `Não é necessário retorno sobre a inativação:\n\n${porUnidade(inativasComExame, linhaExame)}`)
    }
    if (g.repetidosAvulso.length) blocos.push(blocoRepetidos(g.repetidosAvulso, linhaExame))
    return { assunto: `Vidas com exame na competência e fora da relação - ${empresa} - competência ${rotuloMes.value}`, corpo: `${intro}\n\n${blocos.join('\n\n')}\n\n${assinatura}` }
  }
  if (!g.inativadosExame.length) return null
  return {
    assunto: `Exame de inativados - ${empresa} - competência ${rotuloMes.value}`,
    corpo: `${intro}\n\nIdentificamos as pessoas abaixo, que constam na relação da Contabilidade e foram inativadas no SOC dentro da competência, e que realizaram exame (tipo e data na lista). `
      + `Será cobrado o exame de forma avulsa:\n\n${porUnidade(g.inativadosExame, linhaInativado)}\n\n${assinatura}`,
  }
}
const todas = computed(() => ({ semRetorno: semRetorno.value, jaInativas: jaInativas.value, avulsoA: avulsoA.value, avulsoB: avulsoB.value, inativadosExame: inativadosExame.value,
  repetidosSem: repetidosSem.value, repetidosAvulso: repetidosAvulso.value }))
const quantidade = (id) => (id === 1 ? semRetorno.value.length + jaInativas.value.length + repetidosSem.value.length
  : id === 2 ? avulsoA.value.length + avulsoB.value.length + repetidosAvulso.value.length : inativadosExame.value.length)

// Unidades com gente na lista escolhida (modo unidade): cada uma vira um e-mail
const unidades = computed(() => {
  const pessoas = email.value === 1 ? [...semRetorno.value, ...jaInativas.value, ...repetidosSem.value]
    : email.value === 2 ? [...avulsoA.value, ...avulsoB.value, ...repetidosAvulso.value] : inativadosExame.value
  const mapa = new Map()
  for (const d of pessoas) {
    const chave = d.unidade_codigo || ''
    if (!mapa.has(chave)) mapa.set(chave, { codigo: chave, nome: d.unidade || 'Sem unidade', pessoas: [] })
    mapa.get(chave).pessoas.push(d)
  }
  return [...mapa.values()].sort((a, b) => a.nome.localeCompare(b.nome, 'pt-BR'))
})
const grupoDe = (u) => {
  const nos = (lista) => lista.filter((d) => (d.unidade_codigo || '') === u.codigo)
  return { semRetorno: nos(semRetorno.value), jaInativas: nos(jaInativas.value), avulsoA: nos(avulsoA.value), avulsoB: nos(avulsoB.value), inativadosExame: nos(inativadosExame.value),
    repetidosSem: nos(repetidosSem.value), repetidosAvulso: nos(repetidosAvulso.value) }
}
const unidadeAtual = computed(() => unidades.value.find((u) => u.codigo === unidadeVista.value) || unidades.value[0] || null)
const texto = computed(() => {
  if (modo.value === 'empresa') return montar(email.value, empresaEscolhida.value, todas.value)
  return unidadeAtual.value ? montar(email.value, `${empresaEscolhida.value} - ${unidadeAtual.value.nome}`, grupoDe(unidadeAtual.value)) : null
})

// Quem envia e para quem: caixas com chave, e-mail do perfil e e-mails ligados a cada unidade
const remetentes = ref([])
const meuEmail = ref('')
const remetente = ref('')
const contatos = ref({})          // { código da unidade: [{ id, email }] }
const carregando = ref(false)
const novoEmail = ref({})         // texto digitado em cada unidade, antes de ligar
const outros = ref('')            // modo empresa: destinatários a mais, só desta vez
const erro = ref('')

async function carregar() {
  erro.value = ''
  try {
    const dados = await api.emailConciliacao(empresaCodigo.value)
    remetentes.value = dados.remetentes
    meuEmail.value = dados.meu_email
    contatos.value = dados.contatos || {}
    const com = (e) => remetentes.value.find((r) => r.email.toLowerCase() === (e || '').toLowerCase() && r.chave)
    if (!remetentes.value.some((r) => r.email === remetente.value)) remetente.value = (com(dados.meu_email) || remetentes.value.find((r) => r.chave) || remetentes.value[0] || {}).email || ''
    if (!testePara.value) testePara.value = dados.meu_email
  } catch (e) { erro.value = e.message }
}
watch(empresaCodigo, (c) => { if (c) carregar() }, { immediate: true })
const remetenteAtual = computed(() => remetentes.value.find((r) => r.email === remetente.value))
const podeEnviar = computed(() => !!remetenteAtual.value?.chave)

const emailsDa = (u) => (contatos.value[u.codigo] || []).map((c) => c.email)
async function ligar(u) {
  const valor = (novoEmail.value[u.codigo] || '').trim()
  if (!valor || !u.codigo) return
  erro.value = ''
  try {
    const dados = await api.ligarEmailConciliacao({ empresa: empresaCodigo.value, unidades: [u.codigo], email: valor })
    contatos.value = { ...contatos.value, ...dados.contatos }
    novoEmail.value = { ...novoEmail.value, [u.codigo]: '' }
  } catch (e) { erro.value = e.message }
}
async function desligar(u, contato) {
  erro.value = ''
  try {
    await api.desligarEmailConciliacao(contato.id)
    contatos.value = { ...contatos.value, [u.codigo]: (contatos.value[u.codigo] || []).filter((c) => c.id !== contato.id) }
  } catch (e) { erro.value = e.message }
}

// O que vai sair: um e-mail da empresa ou um por unidade (as sem e-mail ligado ficam de fora e são avisadas)
const semEmail = computed(() => (modo.value === 'unidade' ? unidades.value.filter((u) => !u.codigo || !emailsDa(u).length) : []))
const mensagens = computed(() => {
  if (modo.value === 'empresa') {
    const t = montar(email.value, empresaEscolhida.value, todas.value)
    const ligados = [...new Set(unidades.value.flatMap(emailsDa))]
    const para = [...ligados, ...outros.value.split(/[,;\s]+/).filter(Boolean)].join(', ')
    return t ? [{ unidade: '', unidade_nome: '', para, ...t }] : []
  }
  return unidades.value.filter((u) => u.codigo && emailsDa(u).length).map((u) => ({
    unidade: u.codigo, unidade_nome: u.nome, para: emailsDa(u).join(', '),
    ...montar(email.value, `${empresaEscolhida.value} - ${u.nome}`, grupoDe(u)),
  }))
})
const totalPessoas = computed(() => (modo.value === 'empresa' ? quantidade(email.value) : mensagens.value.reduce((s, m) => s + (unidades.value.find((u) => u.codigo === m.unidade)?.pessoas.length || 0), 0)))

const testePara = ref('')
const confirmando = ref(false)
const enviando = ref(false)
const retorno = ref(null)
async function enviar(teste) {
  enviando.value = true
  erro.value = ''
  retorno.value = null
  confirmando.value = false
  try {
    const form = new FormData()
    form.append('arquivo', props.arquivo)
    form.append('envio', JSON.stringify({
      empresa: empresaCodigo.value, lista: email.value, remetente: remetente.value, teste_para: teste ? testePara.value : '',
      mensagens: mensagens.value.map(({ unidade, unidade_nome, para, assunto, corpo }) => ({ unidade, unidade_nome, para, assunto, corpo })),
    }))
    retorno.value = await api.enviarEmailConciliacao(form, { mes: props.competencia, metodo: props.metodo, situacoes: props.situacoes, excluir: props.excluidas })
  } catch (e) { erro.value = e.message } finally { enviando.value = false }
}

async function copiar(que, conteudo) {
  try {
    await navigator.clipboard.writeText(conteudo)
  } catch {
    const area = document.createElement('textarea')
    area.value = conteudo
    document.body.appendChild(area)
    area.select()
    document.execCommand('copy')
    area.remove()
  }
  copiado.value = que
  setTimeout(() => { copiado.value = '' }, 2500)
}
</script>

<template>
  <div class="fundo-modal" @click.self="emit('fechar')">
    <div class="modal cartao" role="dialog" aria-modal="true" aria-labelledby="titulo-email">
      <h2 id="titulo-email">E-mail para RH/DP</h2>
      <p class="explica">Copie o texto ou envie pelo sistema. O envio leva a planilha em anexo (com CPF) e só funciona para quem tem chave.</p>

      <p v-if="!empresas.length" class="fraco">Nenhuma pessoa nas listas desta análise: não há e-mail a escrever.</p>
      <template v-else>
        <div class="linha-campos">
          <label>Empresa
            <Autocompletar :model-value="empresaEscolhida" :opcoes="empresas.map((e) => ({ valor: e.nome, rotulo: `${e.nome} (${e.n})` }))" sem-vazio rotulo="Empresa"
                           @update:model-value="(v) => v && (empresaEscolhida = v)" />
          </label>
          <label>Quem envia
            <select v-model="remetente">
              <option v-for="r in remetentes" :key="r.email" :value="r.email">{{ r.email }} {{ r.chave ? '' : '(sem chave: só copiar)' }}</option>
            </select>
          </label>
        </div>

        <div class="segmentado" role="radiogroup" aria-label="Enviar por">
          <button type="button" role="radio" :aria-checked="modo === 'empresa'" :class="{ ativa: modo === 'empresa' }" @click="modo = 'empresa'">Um e-mail da empresa</button>
          <button type="button" role="radio" :aria-checked="modo === 'unidade'" :class="{ ativa: modo === 'unidade' }" @click="modo = 'unidade'">Um e-mail por unidade</button>
        </div>

        <div class="abas-email" role="tablist">
          <button v-for="e in EMAILS" :key="e.id" type="button" role="tab" :aria-selected="email === e.id" :class="{ ativa: email === e.id }" @click="email = e.id; retorno = null">
            {{ e.id }}. {{ e.rotulo }} <b>{{ quantidade(e.id) }}</b></button>
        </div>

        <p v-if="erro" class="aviso alerta" role="alert">{{ erro }}</p>
        <p v-if="repetidasEntreListas.length" class="aviso alerta">Atenção: estas pessoas aparecem em mais de uma lista desta empresa: {{ repetidasEntreListas.join('; ') }}.</p>
        <p v-if="comRepetido" class="aviso">{{ comRepetido }} {{ comRepetido === 1 ? 'pessoa com nome repetido aparece' : 'pessoas com nome repetido aparecem' }} num bloco à parte do texto (confirmar se são pessoas diferentes ou cadastro duplicado) e também no anexo.</p>

        <!-- Um e-mail por unidade: o "Para" vem dos e-mails ligados à unidade (os mesmos da convocação) -->
        <div v-if="modo === 'unidade' && unidades.length" class="unidades">
          <div v-for="u in unidades" :key="u.codigo || u.nome" class="unidade" :class="{ vista: unidadeAtual && unidadeAtual.codigo === u.codigo }">
            <div class="unidade-topo">
              <button type="button" class="nome-unidade" @click="unidadeVista = u.codigo">{{ u.nome }} <b>({{ u.pessoas.length }})</b></button>
              <span v-if="!u.codigo" class="fraco">sem código de unidade: não dá para ligar e-mail</span>
            </div>
            <div v-if="u.codigo" class="contatos">
              <span v-for="c in contatos[u.codigo] || []" :key="c.id" class="etiqueta">{{ c.email }}
                <button v-if="pode('vidas', 'exclusao')" type="button" class="fantasma" :aria-label="`Desligar ${c.email}`" @click="desligar(u, c)">✕</button></span>
              <span v-if="!(contatos[u.codigo] || []).length" class="fraco">sem e-mail ligado</span>
              <input v-if="pode('vidas', 'inclusao')" v-model="novoEmail[u.codigo]" type="email" placeholder="e-mail do RH" @keydown.enter.prevent="ligar(u)" />
              <button v-if="pode('vidas', 'inclusao')" type="button" @click="ligar(u)">Ligar</button>
            </div>
          </div>
        </div>
        <p v-if="modo === 'unidade' && semEmail.length" class="aviso">{{ semEmail.length }} {{ semEmail.length === 1 ? 'unidade está' : 'unidades estão' }} sem e-mail ligado e ficam de fora do envio.</p>

        <!-- Um e-mail da empresa: o "Para" junta os e-mails ligados às unidades; dá para somar outros só desta vez -->
        <label v-if="modo === 'empresa'">Outros destinatários (só desta vez)
          <input v-model="outros" type="text" placeholder="e-mail1@…, e-mail2@…" />
        </label>

        <template v-if="texto">
          <label>Assunto
            <input :value="texto.assunto" readonly />
          </label>
          <label>Mensagem{{ modo === 'unidade' && unidadeAtual ? ` — ${unidadeAtual.nome}` : '' }}
            <textarea :value="texto.corpo" readonly rows="12"></textarea>
          </label>
          <div class="acoes-modal">
            <button type="button" @click="copiar('corpo', texto.corpo)">{{ copiado === 'corpo' ? 'Copiado!' : 'Copiar mensagem' }}</button>
            <button type="button" @click="copiar('assunto', texto.assunto)">{{ copiado === 'assunto' ? 'Copiado!' : 'Copiar assunto' }}</button>
          </div>

          <p class="anexo">📎 <b>Anexo:</b> a planilha {{ modo === 'unidade' ? 'da unidade' : 'da empresa' }}, a mesma do ZIP (com CPF, uma aba por unidade, com as três listas).
            O texto cita a lista escolhida, com os nomes repetidos num bloco à parte; a planilha traz todas as divergências.</p>

          <div class="envio-caixa">
            <p v-if="!sessao.enviar_email" class="aviso">Seu cadastro não está liberado para enviar e-mails: dá para copiar o texto.</p>
            <p v-else-if="!podeEnviar" class="aviso">Este endereço não tem chave: só dá para copiar o texto. Escolha em "Quem envia" uma caixa com chave para enviar.</p>
            <template v-else>
              <div class="linha-campos">
                <label>E-mail para o teste
                  <input v-model="testePara" type="email" placeholder="seu e-mail" />
                </label>
                <button type="button" :disabled="enviando || !mensagens.length || !testePara" @click="enviar(true)">Enviar teste</button>
              </div>
              <p class="fraco">O teste manda só o primeiro e-mail, com "[TESTE]" no assunto, para o endereço acima. Respostas vão para {{ meuEmail || 'o remetente' }}.</p>
              <button v-if="!confirmando" type="button" class="primario" :disabled="enviando || !mensagens.length" @click="confirmando = true">
                Enviar {{ mensagens.length }} {{ mensagens.length === 1 ? 'e-mail' : 'e-mails' }}…</button>
              <div v-else class="confirmacao" role="alertdialog">
                <p><b>Confirmar o envio?</b> Vão sair {{ mensagens.length }} {{ mensagens.length === 1 ? 'e-mail' : 'e-mails' }} de {{ remetente }} ({{ totalPessoas }} pessoas), cada um com a planilha anexa, com CPF:</p>
                <ul><li v-for="m in mensagens.slice(0, 12)" :key="m.unidade || 'empresa'">{{ m.unidade_nome || empresaEscolhida }} → {{ m.para || 'sem destinatário' }}</li>
                  <li v-if="mensagens.length > 12">… e mais {{ mensagens.length - 12 }}</li></ul>
                <div class="acoes-modal">
                  <button type="button" class="primario" @click="enviar(false)">Confirmar e enviar</button>
                  <button type="button" @click="confirmando = false">Cancelar</button>
                </div>
              </div>
            </template>
          </div>

          <ProgressoRelatorio :ativo="enviando" texto="Enviando… (busca os CPFs no SOC e monta as planilhas)" />
          <div v-if="retorno" class="retorno" role="status">
            <p><b>{{ retorno.teste ? 'Teste enviado' : 'Envio concluído' }}:</b> {{ retorno.enviados }} enviado(s), {{ retorno.falhas }} com problema.</p>
            <ul>
              <li v-for="(r, i) in retorno.resultados" :key="i" :class="{ falha: !r.enviado }">
                {{ r.unidade || empresaEscolhida }}: {{ r.enviado ? `enviado para ${(r.para || []).join(', ')} (${r.pessoas} pessoas)` : r.erro }}</li>
            </ul>
          </div>
        </template>
        <p v-else class="fraco">{{ modo === 'unidade' ? 'Esta lista não tem unidades com gente.' : 'Esta empresa não tem ninguém nesta lista: não há e-mail a enviar.' }}</p>
      </template>

      <div class="acoes-modal"><span class="espaco"></span><button type="button" @click="emit('fechar')">Fechar</button></div>
    </div>
  </div>
</template>

<style scoped>
.fundo-modal { position: fixed; inset: 0; background: rgba(10, 30, 50, .35); display: grid; place-items: center; z-index: 50; padding: 16px; }
.modal { width: min(780px, 100%); max-height: 92vh; overflow-y: auto; display: flex; flex-direction: column; gap: 10px; }
.modal h2 { font-size: 17px; }
.modal label { display: flex; flex-direction: column; gap: 4px; font-size: 13px; font-weight: 600; flex: 1; }
.modal textarea { font: inherit; font-size: 13px; line-height: 1.45; resize: vertical; }
.linha-campos { display: flex; gap: 12px; flex-wrap: wrap; align-items: flex-end; }
.explica { background: var(--superficie-2); border-radius: 10px; padding: 9px 12px; font-size: 12.5px; color: var(--texto-2); margin: 0; }
.segmentado { display: inline-flex; align-self: flex-start; border: 1px solid var(--grade); border-radius: 10px; overflow: hidden; }
.segmentado button { border: 0; border-radius: 0; background: var(--superficie); padding: 7px 14px; cursor: pointer; color: var(--texto-2); }
.segmentado button.ativa { background: var(--marca); color: #fff; font-weight: 600; }
.abas-email { display: flex; flex-wrap: wrap; gap: 6px; }
.abas-email button { border-radius: 99px; padding: 5px 12px; font-size: 13px; }
.abas-email button.ativa { background: var(--marca); color: #fff; }
.aviso { background: var(--superficie-2); border-radius: 10px; padding: 8px 12px; font-size: 12.5px; margin: 0; }
.aviso.alerta { color: var(--texto-b42318); }
.unidades { display: grid; gap: 6px; max-height: 240px; overflow-y: auto; }
.unidade { border: 1px solid var(--grade); border-radius: 10px; padding: 8px 10px; }
.unidade.vista { border-color: var(--destaque); }
.unidade-topo { display: flex; gap: 10px; align-items: center; }
.nome-unidade { background: none; border: 0; padding: 0; cursor: pointer; font-weight: 600; text-align: left; color: var(--texto); }
.contatos { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; margin-top: 6px; font-size: 12.5px; }
.contatos input { font-size: 12.5px; min-width: 190px; }
.etiqueta { display: inline-flex; align-items: center; gap: 4px; background: var(--superficie-2); border-radius: 999px; padding: 3px 4px 3px 10px; }
.acoes-modal { display: flex; gap: 8px; align-items: center; }
.espaco { flex: 1; }
.anexo { margin: 0; font-size: 12.5px; color: var(--texto-2); }
.envio-caixa { display: grid; gap: 8px; border-top: 1px solid var(--grade); padding-top: 10px; }
.confirmacao { background: var(--superficie-2); border-radius: 10px; padding: 10px 12px; font-size: 13px; }
.confirmacao p, .retorno p { margin: 0 0 6px; }
.confirmacao ul, .retorno ul { margin: 0 0 8px; padding-left: 18px; display: grid; gap: 2px; }
.retorno { background: var(--superficie-2); border-radius: 10px; padding: 10px 12px; font-size: 13px; }
.retorno .falha { color: var(--texto-b42318); }
</style>
