import os

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.db import models
from .acesso import AREAS_ATUACAO, limpar_permissoes

class Modulo(models.Model):
    """ Cadastro dos Exporta Dados"""

    TIPO_SAIDA_CHOICES = [ 
        ("json", "JSON"),
        ("csv", "CSV"),
        ("xml", "XML"),
        ("txt", "TXT"),
        ("html", "HTML"),

    ]

    nome = models.CharField(max_length=100)
    codigo = models.CharField(max_length=50, unique=True)
    chave = models.CharField(max_length=255)
    tipo_saida = models.CharField(max_length=10, choices=TIPO_SAIDA_CHOICES, default="json")
    ativo = models.BooleanField(default=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)
    campo_filtro_empresa = models.CharField(max_length=100, blank=True)
    # Nomes dos parâmetros de data variam entre Exporta Dados (ex.: "dataFim" x "datafim").
    # Deixe em branco nos Exporta Dados que não filtram por período de datas.
    campo_data_inicio = models.CharField(max_length=50, default="dataInicio", blank=True)
    campo_data_fim = models.CharField(max_length=50, default="dataFim", blank=True)
    parametros_fixos = models.JSONField(default=dict, blank=True, help_text='Enviados em toda chamada, ex.: {"codexame": "todos"}')
    


    class Meta:
        verbose_name = "módulo (Exporta Dados)"
        verbose_name_plural = "módulos (Exporta Dados)"

    def __str__(self):
        return f"{self.nome} ({self.codigo})"


class Empresa(models.Model):
    """ Empresas clientes, atualizadas a cada sincronização pelo Exporta Dados de Empresas"""

    codigo = models.CharField(max_length=20, unique=True)
    nome = models.CharField(max_length=200, blank=True)
    razao_social = models.CharField(max_length=255, blank=True)
    cnpj = models.CharField(max_length=20, blank=True)
    uf = models.CharField(max_length=2, blank=True)
    ativo = models.BooleanField(default=True)
    atualizado_em = models.DateTimeField(auto_now=True)
    # Definidos pela equipe (a sincronização não mexe): quais módulos a empresa deve usar
    TIPOS = [("hospital", "Hospital"), ("sede", "Sede administrativa")]
    tipo = models.CharField(max_length=10, choices=TIPOS, blank=True,
                            help_text="Vazio = pelo nome (\"HOSPITAL\" no nome = hospital, senão sede administrativa)")
    modulos_aplicaveis = models.JSONField(null=True, blank=True,
                                          help_text="Chaves dos módulos que se aplicam; vazio = os do tipo da empresa")
    # Definida pela equipe (a sincronização não mexe): a empresa é a "Associação" do cadastro de contatos
    uniao = models.ForeignKey("Uniao", null=True, blank=True, on_delete=models.SET_NULL, related_name="empresas",
                              help_text="União à qual esta associação pertence (cadastro de contatos)")
    # Definido pela equipe (a sincronização não mexe): empresas de teste/base. Continuam ativas e consultáveis uma a uma.
    fora_das_telas_gerais = models.BooleanField(
        default=False, help_text="Não entra nos totais, listas e relatórios gerais (só aparece quando a empresa é escolhida)")

    class Meta:
        verbose_name = "empresa"
        verbose_name_plural = "empresas"

    def __str__(self):
        return f"{self.nome} ({self.codigo})"


class Unidade(models.Model):
    """
    Unidades de todas as empresas - Exporta Dados 221150 chamado com a conta principal (uma
    chamada traz tudo). Os outros módulos trazem a unidade às vezes pelo código, às vezes só
    pelo nome: `nome_busca` (sem acento, maiúsculo) é o que liga o nome ao código.
    """

    empresa_codigo = models.CharField(max_length=20)
    codigo = models.CharField(max_length=20)
    nome = models.CharField(max_length=255)
    nome_busca = models.CharField(max_length=255, db_index=True)
    cnpj = models.CharField(max_length=20, blank=True)
    cidade = models.CharField(max_length=100, blank=True)
    uf = models.CharField(max_length=2, blank=True)
    ativa = models.BooleanField(default=True)
    atualizado_em = models.DateTimeField(auto_now=True)
    # Definida pela equipe (a sincronização não mexe): a mesma empresa do SOC pode ter unidades de uniões diferentes,
    # então a união vem da unidade (pelo CNPJ da planilha de hierarquia). Vazia = vale a união da empresa.
    uniao = models.ForeignKey("Uniao", null=True, blank=True, on_delete=models.SET_NULL, related_name="unidades")

    class Meta:
        verbose_name = "unidade"
        verbose_name_plural = "unidades"
        constraints = [models.UniqueConstraint(fields=["empresa_codigo", "codigo"], name="unidade_unica")]

    def __str__(self):
        return f"{self.nome} ({self.empresa_codigo}/{self.codigo})"


class Foto(models.Model):
    """
    Uma versão de um registro dos Exporta Dados que só mostram o estado atual
    (funcionários, convocação de EPI...). Enquanto o registro não muda, a mesma
    versão só tem o `visto_ate` atualizado; quando muda ou some da resposta, a
    versão é fechada em `substituido_em` e, se mudou, nasce uma versão nova.

    Estado numa data D: visto_desde <= D e (substituido_em é nulo ou > D).

    `dados` tem só os campos que as telas usam e decide quando nasce versão nova; `dados_soc` guarda o
    registro inteiro como veio do SOC (CPF, contatos...), para consulta, e é atualizado sem criar versão.
    """

    modulo = models.ForeignKey(Modulo, on_delete=models.PROTECT, related_name="fotos")
    empresa_codigo = models.CharField(max_length=20)
    escopo = models.CharField(max_length=50, blank=True, help_text="Recorte da consulta, ex.: código da unidade")
    chave = models.CharField(max_length=200, help_text="Identificador natural do registro dentro do módulo")
    dados = models.JSONField()
    dados_soc = models.JSONField(default=dict, blank=True, help_text="Registro completo como veio do SOC")
    hash = models.CharField(max_length=64)
    visto_desde = models.DateTimeField()
    visto_ate = models.DateTimeField()
    substituido_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "versão de cadastro"
        verbose_name_plural = "histórico dos cadastros"
        indexes = [
            models.Index(fields=["modulo", "empresa_codigo", "escopo", "substituido_em"]),
            models.Index(fields=["modulo", "empresa_codigo", "chave"]),
        ]

    def __str__(self):
        return f"{self.modulo.nome} - empresa {self.empresa_codigo} - {self.chave}"


class ExecucaoSincronizacao(models.Model):
    """ Registro de cada rodada de sincronização, por módulo e empresa"""

    STATUS_CHOICES = [
        ("ok", "OK"),
        ("erro", "Erro"),
    ]

    modulo = models.ForeignKey(Modulo, on_delete=models.PROTECT, related_name="execucoes")
    empresa_codigo = models.CharField(max_length=20, blank=True)
    janela_inicio = models.DateField(null=True, blank=True, help_text="Período buscado (módulos com histórico)")
    janela_fim = models.DateField(null=True, blank=True)
    iniciado_em = models.DateTimeField()
    finalizado_em = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="ok")
    chamadas = models.PositiveIntegerField(default=0)
    registros = models.PositiveIntegerField(default=0)
    novos = models.PositiveIntegerField(default=0)
    alterados = models.PositiveIntegerField(default=0)
    removidos = models.PositiveIntegerField(default=0)
    mensagem = models.TextField(blank=True)

    class Meta:
        verbose_name = "execução da sincronização"
        verbose_name_plural = "execuções da sincronização"

    def __str__(self):
        return f"{self.modulo.nome} - empresa {self.empresa_codigo or 'todas'} - {self.iniciado_em:%d/%m/%Y %H:%M} ({self.status})"


class RegistroSoc(models.Model):
    """
    Base dos registros com histórico (exames, GED, agenda...). Uma linha por registro
    do SOC: buscar o mesmo período de novo atualiza a linha, nunca duplica. As colunas são o
    que as telas usam; `dados_soc` guarda a linha inteira como veio do SOC (nome, CPF, CID,
    resultado...), para consulta. Decisão de 11/12/2026, com liberação da área de inovação.
    """

    empresa_codigo = models.CharField(max_length=20)
    primeira_vez_visto = models.DateTimeField()
    atualizado_em = models.DateTimeField()
    removido_no_soc = models.DateTimeField(null=True, blank=True, help_text="Sumiu do SOC numa nova busca do período")
    dados_soc = models.JSONField(default=dict, blank=True, help_text="Linha completa como veio do SOC")

    class Meta:
        abstract = True


class Ficha(RegistroSoc):
    """ Atendimento (ficha clínica) - Exporta Dados 201173, substitui o ficha.xml"""

    sequencia_ficha = models.CharField(max_length=30)
    funcionario_codigo = models.CharField(max_length=20, blank=True)
    data_ficha = models.DateField(null=True, blank=True)
    tipo_ficha = models.CharField(max_length=10, blank=True, help_text="1 Admissional, 2 Periódico, 3 Retorno, 4 Mudança de função, 5 Demissional...")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["empresa_codigo", "sequencia_ficha"], name="ficha_unica")]
        indexes = [models.Index(fields=["empresa_codigo", "data_ficha"])]


class ExameDaFicha(RegistroSoc):
    """Exame feito dentro de uma ficha. O resultado e os demais dados da linha ficam em `dados_soc`."""

    sequencia_resultado = models.CharField(max_length=30)
    sequencia_ficha = models.CharField(max_length=30)
    data_ficha = models.DateField(null=True, blank=True)
    data_exame = models.DateField(null=True, blank=True)
    codigo_exame = models.CharField(max_length=30, blank=True)
    nome_exame = models.CharField(max_length=200, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["empresa_codigo", "sequencia_resultado"], name="exame_da_ficha_unico")]
        indexes = [models.Index(fields=["empresa_codigo", "data_ficha"])]


class ParecerFicha(RegistroSoc):
    """
    Parecer do ASO por atendimento - Exporta Dados 222203 (Exames realizados por data). Só lista
    fichas com exame realizado; o parecer vem pela ficha, mesmo quando o ASO não tem data.
    """

    sequencia_ficha = models.CharField(max_length=30)
    funcionario_codigo = models.CharField(max_length=20, blank=True)
    data_ficha = models.DateField(null=True, blank=True)
    tipo_ficha = models.CharField(max_length=10, blank=True)
    parecer = models.CharField(max_length=50, blank=True, help_text="Texto do SOC: Apto para Função / Inapto para Função / Pendente")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["empresa_codigo", "sequencia_ficha"], name="parecer_ficha_unico")]
        indexes = [models.Index(fields=["empresa_codigo", "data_ficha"])]


class Documento(RegistroSoc):
    """ Arquivo do SOCGED - Exporta Dados 219635, substitui o ged.xml"""

    codigo_arquivo = models.CharField(max_length=30)
    codigo_ged = models.CharField(max_length=30, blank=True)
    nome_ged = models.CharField(max_length=255, blank=True)
    tipo_ged = models.CharField(max_length=10, blank=True, help_text="4 PCMSO, 14 PGR, 5 LTCAT, 6/7 Laudos, 9 OS, 40 Evidências...")
    unidade_codigo = models.CharField(max_length=20, blank=True)
    funcionario_codigo = models.CharField(max_length=20, blank=True)
    data_upload = models.DateField(null=True, blank=True)
    data_emissao = models.DateField(null=True, blank=True)
    data_validade = models.DateField(null=True, blank=True)
    assinado_digitalmente = models.BooleanField(default=False)
    criado_socnet = models.BooleanField(default=False)
    sequencia_ficha = models.CharField(max_length=30, blank=True, help_text="Ficha clínica do documento (ASO, ficha, pedido...)")
    conteudo_arquivo = models.CharField(max_length=10, blank=True,
                                        help_text="Pelo nome do arquivo (o nome não é gravado): ASO, FICHA, PEDIDO, TERMO ou OUTRO")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["empresa_codigo", "codigo_arquivo"], name="documento_unico")]
        indexes = [models.Index(fields=["empresa_codigo", "tipo_ged", "data_upload"]),
                   models.Index(fields=["empresa_codigo", "sequencia_ficha"])]


class Compromisso(RegistroSoc):
    """ Agendamento da agenda (tela 236) - Exporta Dados 221447, substitui o agenda_compro.xml"""

    codigo_agendamento = models.CharField(max_length=30)
    funcionario_codigo = models.CharField(max_length=20, blank=True)
    unidade_nome = models.CharField(max_length=200, blank=True)
    tipo_compromisso = models.CharField(max_length=10, blank=True)
    nome_tipo_compromisso = models.CharField(max_length=100, blank=True)
    data_compromisso = models.DateField(null=True, blank=True)
    hora_inicio = models.CharField(max_length=10, blank=True)
    hora_chegada = models.CharField(max_length=10, blank=True, help_text="Preenchida = atividade ambulatorial (regra do backup)")
    hora_saida = models.CharField(max_length=10, blank=True)
    situacao = models.CharField(max_length=50, blank=True)
    remarcado = models.BooleanField(default=False)
    data_inclusao = models.DateField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["empresa_codigo", "codigo_agendamento"], name="compromisso_unico")]
        indexes = [models.Index(fields=["empresa_codigo", "data_compromisso"])]


class Ocorrencia(RegistroSoc):
    """ Registro de ocorrência - Exporta Dados 221449, substitui o registro_ocorrencia.xml"""

    codigo_ocorrencia = models.CharField(max_length=30)
    tipo_registro = models.CharField(max_length=100, blank=True)
    eh_acidente = models.BooleanField(default=False, help_text="ACDP ou ASDP (tipos 2 e 3 do backup)")
    data_ocorrencia = models.DateField(null=True, blank=True)
    unidade_codigo = models.CharField(max_length=20, blank=True)
    setor_codigo = models.CharField(max_length=20, blank=True)
    dias_perdidos = models.IntegerField(null=True, blank=True)
    dias_debitados = models.IntegerField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["empresa_codigo", "codigo_ocorrencia"], name="ocorrencia_unica")]
        indexes = [models.Index(fields=["empresa_codigo", "data_ocorrencia"])]


class EntregaEpi(RegistroSoc):
    """
    Entrega de EPI - Exporta Dados 221732 ("Entrega de EPI Integração 2.0", 06/10/2026; antes 202988, sem
    funcionário). Traz o nome do funcionário, setor, cargo, data da troca e a assinatura biométrica.
    O código e a unidade do funcionário não vêm: são achados pelo nome no cadastro de funcionários
    (unidade atual). Sem CPF.
    """

    codigo_entrega = models.CharField(max_length=30)
    data_entrega = models.DateField(null=True, blank=True)
    codigo_epi = models.CharField(max_length=30, blank=True)
    nome_epi = models.CharField(max_length=200, blank=True)
    quantidade = models.IntegerField(null=True, blank=True)
    data_troca = models.DateField(null=True, blank=True)
    funcionario_nome = models.CharField(max_length=200, blank=True)
    funcionario_codigo = models.CharField(max_length=20, blank=True, help_text="Achado pelo nome no cadastro de funcionários")
    matricula = models.CharField(max_length=30, blank=True)
    unidade_codigo = models.CharField(max_length=20, blank=True, help_text="Unidade atual do funcionário")
    setor_codigo = models.CharField(max_length=20, blank=True)
    setor_nome = models.CharField(max_length=200, blank=True)
    cargo_codigo = models.CharField(max_length=20, blank=True)
    cargo_nome = models.CharField(max_length=200, blank=True)
    assinatura_biometrica = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["empresa_codigo", "codigo_entrega"], name="entrega_epi_unica")]
        indexes = [models.Index(fields=["empresa_codigo", "data_entrega"])]


class Atestado(RegistroSoc):
    """ Atestado de saúde cadastrado (absenteísmo) - Exporta Dados 220505, sem CID"""

    codigo_atestado = models.CharField(max_length=30)
    funcionario_codigo = models.CharField(max_length=20, blank=True)
    unidade_nome = models.CharField(max_length=200, blank=True)
    setor_nome = models.CharField(max_length=200, blank=True)
    cargo_nome = models.CharField(max_length=200, blank=True)
    tipo_atestado = models.CharField(max_length=10, blank=True)
    data_ficha = models.DateField(null=True, blank=True)
    data_inicio = models.DateField(null=True, blank=True)
    data_fim = models.DateField(null=True, blank=True)
    dias_afastados = models.IntegerField(null=True, blank=True)
    horas_afastado = models.CharField(max_length=10, blank=True)
    tipo_licenca = models.CharField(max_length=100, blank=True)
    data_criacao = models.DateField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["empresa_codigo", "codigo_atestado"], name="atestado_unico")]
        indexes = [models.Index(fields=["empresa_codigo", "data_ficha"])]


class Aso(RegistroSoc):
    """ ASO emitido - Exporta Dados 201172 (sem código próprio: funcionário + data + tipo)"""

    funcionario_codigo = models.CharField(max_length=20)
    data_aso = models.DateField(null=True, blank=True)
    tipo_aso = models.CharField(max_length=50)
    parecer = models.CharField(max_length=50, blank=True, help_text="Apto / inapto (código do SOC)")
    validade = models.CharField(max_length=50, blank=True)
    data_ficha = models.DateField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["empresa_codigo", "funcionario_codigo", "data_aso", "tipo_aso"], name="aso_unico")]
        indexes = [models.Index(fields=["empresa_codigo", "data_aso"])]


class AtestadoRecebido(models.Model):
    """
    Atestado enviado pelo app MEUSOC (tela 1239 - Documentos Recebidos), baixado pelo robô.
    A planilha não tem código do atestado nem do funcionário: ele é identificado por empresa +
    funcionário (hash do nome) + data do envio. A linha inteira da planilha (nome, mensagem de
    reprovação...) fica em `dados_soc`, para consulta.
    """

    empresa_codigo = models.CharField(max_length=20)
    funcionario_hash = models.CharField(max_length=64)
    data_envio = models.DateField()
    ordem = models.PositiveSmallIntegerField(default=1, help_text="Mais de um envio do mesmo funcionário no mesmo dia")
    unidade_nome = models.CharField(max_length=200, blank=True)
    setor_nome = models.CharField(max_length=200, blank=True)
    cargo_nome = models.CharField(max_length=200, blank=True)
    status = models.CharField(max_length=50, blank=True)
    analisado = models.BooleanField(default=False, help_text="Aprovado, reprovado ou aguardando ajustes (regra do backup)")
    data_ultima_movimentacao = models.DateField(null=True, blank=True)
    historico_status = models.JSONField(default=list, blank=True, help_text="[{status, visto_em}] a cada mudança")
    dados_soc = models.JSONField(default=dict, blank=True, help_text="Linha completa da planilha do SOC")
    primeira_vez_visto = models.DateTimeField()
    atualizado_em = models.DateTimeField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["empresa_codigo", "funcionario_hash", "data_envio", "ordem"],
                                               name="atestado_recebido_unico")]
        indexes = [models.Index(fields=["empresa_codigo", "data_ultima_movimentacao"])]


class SaldoEstoque(models.Model):
    """ Saldo atual de um item (tela 1066). As mudanças de saldo viram MovimentacaoEstoque."""

    TIPOS = [("EPI", "EPI"), ("MEDICAMENTO", "Medicamento")]

    empresa_codigo = models.CharField(max_length=20)
    unidade_codigo = models.CharField(max_length=20, blank=True)
    tipo = models.CharField(max_length=15, choices=TIPOS)
    item_codigo = models.CharField(max_length=30)
    tamanho = models.CharField(max_length=30, blank=True)
    unidade_nome = models.CharField(max_length=200, blank=True)
    item_nome = models.CharField(max_length=255, blank=True)
    quantidade_minima = models.IntegerField(null=True, blank=True)
    saldo = models.IntegerField(null=True, blank=True)
    ca = models.CharField(max_length=30, blank=True)
    primeira_vez_visto = models.DateTimeField()
    atualizado_em = models.DateTimeField()
    removido_no_soc = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["empresa_codigo", "unidade_codigo", "tipo", "item_codigo", "tamanho"],
                                               name="saldo_estoque_unico")]


class MovimentacaoEstoque(models.Model):
    """ Mudança de saldo percebida entre duas fotos da tela 1066 (o SOC não informa as movimentações)."""

    saldo = models.ForeignKey(SaldoEstoque, on_delete=models.CASCADE, related_name="movimentacoes")
    detectada_em = models.DateTimeField()
    saldo_anterior = models.IntegerField(null=True, blank=True)
    saldo_novo = models.IntegerField(null=True, blank=True)


class DoseVacina(models.Model):
    """ Dose aplicada (tela 348). Funcionário só por hash do nome; CPF, matrícula e observações não são baixados."""

    empresa_codigo = models.CharField(max_length=20)
    funcionario_hash = models.CharField(max_length=64)
    vacina = models.CharField(max_length=200)
    campanha = models.CharField(max_length=200, blank=True)
    dose = models.PositiveSmallIntegerField()
    ordem = models.PositiveSmallIntegerField(default=1, help_text="Linhas idênticas repetidas no SOC (lançamento duplicado)")
    data_aplicacao = models.DateField()
    data_proxima_dose = models.DateField(null=True, blank=True)
    unidade_atendimento = models.CharField(max_length=200, blank=True)
    local_administracao = models.CharField(max_length=200, blank=True)
    unidade_nome = models.CharField(max_length=200, blank=True)
    setor_nome = models.CharField(max_length=200, blank=True)
    cargo_nome = models.CharField(max_length=200, blank=True)
    validade = models.CharField(max_length=50, blank=True)
    primeira_vez_visto = models.DateTimeField()
    atualizado_em = models.DateTimeField()

    class Meta:
        # A mesma dose da mesma vacina pode vir em campanhas diferentes (ex.: Febre Amarela em 2023 e em 2024)
        constraints = [models.UniqueConstraint(fields=["empresa_codigo", "funcionario_hash", "vacina", "campanha", "dose", "ordem"],
                                               name="dose_vacina_unica_por_campanha")]
        indexes = [models.Index(fields=["empresa_codigo", "data_aplicacao"])]


class Questionario(models.Model):
    """
    Questionário digital (tela 1626), lido pelo robô direto na tela: lista (código, nome, datas),
    informações (anônimo, personalização = modelo) e "Monitorar respostas" (totais de links).
    Só totais - a lista de quem respondeu não é aberta.
    """

    empresa_codigo = models.CharField(max_length=20)
    codigo = models.CharField(max_length=20)
    nome = models.CharField(max_length=255, blank=True)
    modelo = models.CharField(max_length=255, blank=True, help_text="Personalização do questionário")
    anonimo = models.BooleanField(null=True, blank=True)
    data_inicio = models.DateField(null=True, blank=True)
    data_fim = models.DateField(null=True, blank=True)
    previsto = models.BooleanField(default=False, help_text="Ainda não iniciado: o SOC não oferece \"Monitorar respostas\"")
    todos_funcionarios = models.BooleanField(null=True, blank=True, help_text="Configurar link: enviado a todos os funcionários da empresa")
    publico_alvo = models.JSONField(default=list, blank=True, help_text="Configurar link: [{unidade, setor, cargo}] com os nomes do SOC")
    links_gerados = models.IntegerField(null=True, blank=True)
    links_respondidos = models.IntegerField(null=True, blank=True)
    links_pendentes = models.IntegerField(null=True, blank=True)
    historico_totais = models.JSONField(default=list, blank=True, help_text="[{gerados, respondidos, pendentes, visto_em}] a cada mudança")
    detalhado_em = models.DateTimeField(null=True, blank=True, help_text="Última leitura dos totais")
    primeira_vez_visto = models.DateTimeField()
    atualizado_em = models.DateTimeField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["empresa_codigo", "codigo"], name="questionario_unico")]
        indexes = [models.Index(fields=["empresa_codigo", "data_inicio"])]


class RegistroExportado(models.Model):
    """ Registro dos Exporta Dados"""

    modulo = models.ForeignKey(Modulo, on_delete=models.CASCADE, related_name="registros")
    empresa_codigo =  models.CharField(max_length=50)
    data_evento = models.DateTimeField(null=True, blank=True)
    dados_bruto = models.JSONField()
    sincronizado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "registro exportado"
        verbose_name_plural = "registros exportados"

    def __str__(self):
        return f"Registro {self.modulo.nome} -  empresa {self.empresa_codigo} ({self.data_evento})"
    


class PerfilPermissoes(models.Model):
    """
    Perfil de acesso reutilizável (ex.: "Enfermagem"): o que se pode fazer em cada tela. Mudou o perfil, muda para todos
    os usuários ligados a ele. As empresas e unidades continuam sendo de cada usuário (PerfilAcesso).
    """

    nome = models.CharField("Nome do perfil", max_length=100, unique=True)
    permissoes = models.JSONField("Permissões", default=dict, blank=True,
                                  help_text="{tela: [ações]}, chaves de core/acesso.py. Tela de fora = sem acesso")
    area = models.CharField("Área de atuação", max_length=12, choices=AREAS_ATUACAO, blank=True,
                            help_text="Sai no acompanhamento da homologação registrado por quem tem este perfil")

    class Meta:
        verbose_name = "perfil de acesso"
        verbose_name_plural = "perfis de acesso"
        ordering = ["nome"]

    def __str__(self):
        return self.nome

    def save(self, *args, **kwargs):
        self.permissoes = limpar_permissoes(self.permissoes)
        super().save(*args, **kwargs)


class PerfilAcesso(models.Model):
    """
    Quem enxerga o quê na interface. Equipe interna: `todas_empresas`. Cliente: as empresas
    da lista (inteiras) e/ou só algumas unidades (ex.: diretor de uma unidade escolar - vê só
    as unidades dele, sem os números da empresa toda). Usuário sem perfil não vê nada.
    O que a pessoa faz nas telas vem do perfil escolhido ou, sem perfil, das permissões individuais.
    """

    usuario = models.OneToOneField("auth.User", on_delete=models.CASCADE, related_name="perfil_acesso")
    todas_empresas = models.BooleanField(default=False, help_text="Equipe interna: vê todas as empresas ativas")
    empresas = models.ManyToManyField(Empresa, blank=True, related_name="perfis_acesso")
    unidades = models.ManyToManyField(Unidade, blank=True, related_name="perfis_acesso",
                                      help_text="Acesso só a estas unidades (sem a empresa inteira)")
    telas = models.JSONField(default=list, blank=True,
                             help_text="Telas liberadas (chaves de core/acesso.py). Lista de antes dos perfis. Vazia = nenhuma tela")
    trocar_senha = models.BooleanField("Trocar senha no próximo login", default=False,
                                       help_text="Marcado = precisa criar uma senha nova ao entrar")
    perfil_permissoes = models.ForeignKey(PerfilPermissoes, verbose_name="Perfil", null=True, blank=True,
                                          on_delete=models.PROTECT, related_name="usuarios",
                                          help_text="Vazio = valem as permissões individuais")
    permissoes = models.JSONField("Permissões individuais", default=dict, blank=True,
                                  help_text="Só sem perfil. {tela: [ações]}, chaves de core/acesso.py")
    pode_enviar_email = models.BooleanField(
        "Pode enviar e-mails", default=False,
        help_text="Convocação e conciliação de vidas (anexos com CPF). Só equipe interna; o perfil não libera.")
    pode_enviar_avisos = models.BooleanField(
        "Pode enviar avisos", default=False,
        help_text="Recados no sino, para a equipe ou para todos os usuários. Só equipe interna; o perfil não libera.")
    area = models.CharField("Área de atuação", max_length=12, choices=AREAS_ATUACAO, blank=True,
                            help_text="Vazia = a do perfil escolhido")

    class Meta:
        verbose_name = "acesso do usuário"
        verbose_name_plural = "acessos dos usuários"

    def __str__(self):
        return f"{self.usuario.username} ({'todas as empresas' if self.todas_empresas else 'cliente'})"

    def save(self, *args, **kwargs):
        # Com perfil, quem manda é o perfil: não sobram permissões individuais escondidas
        self.permissoes = {} if self.perfil_permissoes_id else limpar_permissoes(self.permissoes)
        super().save(*args, **kwargs)


class PresencaTreinamento(RegistroSoc):
    """
    Lista de presença de treinamento - Exporta Dados 215300, substitui o turma_funcionario.xml.
    O SOC manda uma linha por funcionário em cada chamada (turma de 3 dias = 3 linhas, e pode
    haver mais de uma chamada no mesmo dia, em linhas idênticas): aqui fica uma linha por
    funcionário + turma + dia, com quantas chamadas e em quantas ele estava presente.
    A turma não tem código no Exporta Dados: o nome liga com o Cadastro de Turmas (219639, nas fotos).
    """

    funcionario_codigo = models.CharField(max_length=20)
    nome_turma = models.CharField(max_length=255)
    data_lista = models.DateField()
    unidade_nome = models.CharField(max_length=200, blank=True)
    setor_nome = models.CharField(max_length=200, blank=True)
    cargo_nome = models.CharField(max_length=200, blank=True)
    chamadas = models.PositiveSmallIntegerField(default=1)
    presencas = models.PositiveSmallIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["empresa_codigo", "funcionario_codigo", "nome_turma", "data_lista"],
                                               name="presenca_treinamento_unica")]
        indexes = [models.Index(fields=["empresa_codigo", "data_lista"])]


class EnvioConciliacao(models.Model):
    """
    E-mail da Conciliação de vidas enviado (ou tentado) às unidades/RHs: quem mandou, de qual caixa, para quem, quando e
    quantas pessoas iam no anexo. O anexo (com nome e CPF) não é guardado. "teste" = envio de teste ao próprio e-mail.
    """

    empresa_codigo = models.CharField(max_length=20)
    unidade_codigo = models.CharField(max_length=255, blank=True, help_text="Vazio = e-mail da empresa inteira")
    unidade_nome = models.CharField(max_length=255, blank=True)
    competencia = models.DateField(help_text="Mês da conciliação (dia 1)")
    lista = models.PositiveSmallIntegerField(help_text="1 = sem retorno, 2 = exame avulso, 3 = inativados com exame")
    remetente = models.CharField(max_length=254)
    destinatarios = models.TextField(help_text="E-mails separados por vírgula")
    assunto = models.CharField(max_length=255)
    corpo = models.TextField()
    pessoas = models.PositiveIntegerField(default=0, help_text="Pessoas na planilha anexa")
    teste = models.BooleanField(default=False)
    enviado_por = models.ForeignKey("auth.User", on_delete=models.SET_NULL, null=True, related_name="+")
    enviado_em = models.DateTimeField(auto_now_add=True)
    sucesso = models.BooleanField(default=False)
    erro = models.TextField(blank=True)

    class Meta:
        verbose_name = "e-mail de conciliação enviado"
        verbose_name_plural = "e-mails de conciliação enviados"
        indexes = [models.Index(fields=["empresa_codigo", "enviado_em"])]

    def __str__(self):
        return f"{self.empresa_codigo}/{self.unidade_nome or 'empresa'} -> {self.destinatarios} ({self.enviado_em:%d/%m/%Y})"


class ConvocacaoExame(models.Model):
    """
    Exame exigido de um funcionário (Convocação de exames, Exporta Dados 221202), com histórico.

    Uma linha por versão de funcionário + exame: quando a data de "refazer" ou o último pedido
    mudam (o exame foi feito, a periodicidade mudou...), a versão é fechada em `substituido_em`
    e nasce outra. Assim continua possível saber o que estava previsto para cada mês depois
    que o exame é realizado. A linha inteira do SOC (CPF, contatos...) fica em `dados_soc`, para consulta.
    """

    empresa_codigo = models.CharField(max_length=20)
    funcionario_codigo = models.CharField(max_length=20)
    codigo_exame = models.CharField(max_length=30)
    nome_exame = models.CharField(max_length=200, blank=True)
    nome_funcionario = models.CharField(max_length=200, blank=True)
    situacao_funcionario = models.CharField(max_length=30, blank=True)
    unidade_nome = models.CharField(max_length=255, blank=True)
    unidade_codigo = models.CharField(max_length=20, blank=True, help_text="Achado pelo nome no cadastro de unidades")
    cnpj_unidade = models.CharField(max_length=20, blank=True)
    setor = models.CharField(max_length=200, blank=True)
    cargo = models.CharField(max_length=200, blank=True)
    data_admissao = models.DateField(null=True, blank=True)
    ultimo_pedido = models.DateField(null=True, blank=True)
    data_resultado = models.DateField(null=True, blank=True)
    tipo_ultimo_exame = models.CharField(max_length=60, blank=True)
    periodicidade = models.PositiveSmallIntegerField(null=True, blank=True, help_text="Meses")
    refazer = models.DateField(null=True, blank=True)
    refazer_calculado = models.BooleanField(default=False, help_text="O SOC não informou: calculado (resultado, pedido ou admissão + periodicidade)")
    origem = models.CharField(max_length=255, blank=True, help_text="Risco ou motivo que exige o exame")
    dados_soc = models.JSONField(default=dict, blank=True, help_text="Linha completa como veio do SOC")
    visto_desde = models.DateTimeField()
    visto_ate = models.DateTimeField()
    substituido_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["empresa_codigo", "substituido_em"]),
            models.Index(fields=["empresa_codigo", "funcionario_codigo", "codigo_exame"]),
            models.Index(fields=["empresa_codigo", "refazer"]),
        ]

    def __str__(self):
        return f"{self.empresa_codigo}/{self.funcionario_codigo} {self.nome_exame} - refazer {self.refazer}"


class AjusteConvocacao(models.Model):
    """
    Data de "refazer em" ajustada pela equipe (o SOC não deixa corrigir). Vale só neste sistema
    (tela, alertas, exportação) e termina sozinho quando o SOC registrar um exame mais novo para o
    funcionário (último pedido diferente do que havia no ajuste). Nada é apagado: fica o histórico.
    """

    MOTIVOS = [
        ("periodicidade", "Periodicidade alterada"),
        ("outra_empresa", "Exame feito em outra empresa (histórico não migrado)"),
        ("admissional", "Admissional como referência"),
        ("cadastro", "Erro de cadastro no SOC"),
        ("outro", "Outro"),
    ]

    empresa_codigo = models.CharField(max_length=20)
    funcionario_codigo = models.CharField(max_length=20)
    codigo_exame = models.CharField(max_length=30)
    nome_funcionario = models.CharField(max_length=200, blank=True)
    nome_exame = models.CharField(max_length=200, blank=True)
    data_soc = models.DateField(null=True, blank=True, help_text="\"Refazer em\" do SOC no momento do ajuste")
    ultimo_pedido_soc = models.DateField(null=True, blank=True, help_text="Último pedido do SOC no momento do ajuste")
    nova_data = models.DateField()
    motivo = models.CharField(max_length=20, choices=MOTIVOS)
    observacao = models.TextField(blank=True)
    criado_por = models.ForeignKey("auth.User", on_delete=models.SET_NULL, null=True, related_name="+")
    criado_em = models.DateTimeField(auto_now_add=True)
    encerrado_em = models.DateTimeField(null=True, blank=True)
    encerrado_por = models.ForeignKey("auth.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    motivo_encerramento = models.CharField(max_length=100, blank=True)

    class Meta:
        indexes = [models.Index(fields=["empresa_codigo", "funcionario_codigo", "codigo_exame"]),
                   models.Index(fields=["empresa_codigo", "encerrado_em"])]

    def __str__(self):
        return f"{self.empresa_codigo}/{self.funcionario_codigo} {self.nome_exame}: {self.data_soc} -> {self.nova_data}"


class EnvioConvocacao(models.Model):
    """
    E-mail de convocação enviado (ou tentado) para o responsável de uma unidade: fica o registro de quem
    mandou, para quem, quando e quantos funcionários iam no anexo. O anexo (com nome e CPF) não é guardado.
    """

    empresa_codigo = models.CharField(max_length=20)
    unidade_codigo = models.CharField(max_length=20, blank=True)
    unidade_nome = models.CharField(max_length=255, blank=True)
    mes = models.DateField(help_text="Mês de referência (dia 1)")
    remetente = models.CharField(max_length=254)
    destinatarios = models.TextField(help_text="E-mails separados por vírgula")
    assunto = models.CharField(max_length=255)
    corpo = models.TextField()
    funcionarios = models.PositiveIntegerField(default=0, help_text="Funcionários no relatório anexo")
    enviado_por = models.ForeignKey("auth.User", on_delete=models.SET_NULL, null=True, related_name="+")
    enviado_em = models.DateTimeField(auto_now_add=True)
    sucesso = models.BooleanField(default=False)
    erro = models.TextField(blank=True)

    class Meta:
        verbose_name = "e-mail de convocação enviado"
        verbose_name_plural = "e-mails de convocação enviados"
        indexes = [models.Index(fields=["empresa_codigo", "enviado_em"])]

    def __str__(self):
        return f"{self.empresa_codigo}/{self.unidade_nome} -> {self.destinatarios} ({self.enviado_em:%d/%m/%Y})"


class DuplicidadeDescartada(models.Model):
    """Grupo de "possível cadastro duplicado" que a equipe confirmou não ser a mesma pessoa (homônimos)."""

    empresa_codigo = models.CharField(max_length=20)
    chave = models.CharField(max_length=300, help_text="Nome sem acento | data de nascimento")
    codigos = models.CharField(max_length=300, help_text="Códigos dos cadastros, em ordem, separados por vírgula")
    criado_por = models.ForeignKey("auth.User", on_delete=models.SET_NULL, null=True, related_name="+")
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["empresa_codigo", "chave", "codigos"], name="duplicidade_descartada_unica")]


class LancamentoEstoque(models.Model):
    """
    Entrada ou saída de estoque de EPI/medicamento (tela 1063 - Movimentação do Estoque), lida
    pelo robô. Cada linha da tela traz um JSON com tudo (empresa, unidade, item, CA/tamanho ou
    lote, data, quantidade, entrada/saída, valores, nota fiscal). A observação (texto livre) não
    é gravada. Cada busca substitui os lançamentos do período (empresa + tipo de item).
    """

    TIPOS_ITEM = [("EPI", "EPI"), ("MEDICAMENTO", "Medicamento")]
    MOVIMENTOS = [("ENTRADA", "Entrada"), ("SAIDA", "Saída")]

    empresa_codigo = models.CharField(max_length=20)
    tipo_item = models.CharField(max_length=15, choices=TIPOS_ITEM)
    unidade_codigo = models.CharField(max_length=20, blank=True)
    unidade_nome = models.CharField(max_length=255, blank=True)
    item_codigo = models.CharField(max_length=30)
    item_nome = models.CharField(max_length=255, blank=True)
    ca = models.CharField(max_length=30, blank=True)
    tamanho = models.CharField(max_length=30, blank=True)
    lote = models.CharField(max_length=60, blank=True)
    unidade_medida = models.CharField(max_length=10, blank=True)
    data = models.DateField()
    movimento = models.CharField(max_length=10, choices=MOVIMENTOS)
    quantidade = models.IntegerField(default=0)
    valor_unitario = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    valor_total = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    nota_fiscal = models.CharField(max_length=60, blank=True)
    codigo_soc = models.CharField(max_length=60, blank=True, help_text="Identificador da linha na tela (rowid criptografado)")
    gravado_em = models.DateTimeField()

    class Meta:
        indexes = [models.Index(fields=["empresa_codigo", "tipo_item", "data"]),
                   models.Index(fields=["empresa_codigo", "unidade_codigo", "data"])]

    def __str__(self):
        return f"{self.empresa_codigo} {self.get_movimento_display()} {self.quantidade} × {self.item_nome} em {self.data}"


# ----------------------------------------------------------------- planilha "Controles Suporte de Sistemas" (Google Sheets)

class TreinamentoImplantacao(models.Model):
    """
    Treinamento de implantação de um módulo do SOC numa unidade (abas "Treinamentos unidades - AAAA").
    A planilha é a fonte: cada leitura substitui as linhas do ano. A unidade é ligada ao SOC pelo CNPJ.
    """

    ano = models.PositiveSmallIntegerField()
    cnpj = models.CharField(max_length=20, help_text="Só dígitos")
    instituicao = models.CharField(max_length=255, blank=True)
    perfil = models.CharField(max_length=60, blank=True)
    uniao = models.CharField(max_length=60, blank=True)
    campo = models.CharField(max_length=60, blank=True)
    cidade = models.CharField(max_length=100, blank=True)
    estado = models.CharField(max_length=60, blank=True)
    responsavel_unidade = models.CharField(max_length=100, blank=True, help_text="Analista do suporte que acompanha a unidade")
    modulo = models.CharField(max_length=30)
    situacao_planilha = models.CharField(max_length=30, blank=True, help_text="SIM / NÃO / NÃO SE APLICA (resumo da planilha)")
    responsavel_previsto = models.CharField(max_length=100, blank=True)
    data_prevista = models.DateField(null=True, blank=True)
    responsavel_realizacao = models.CharField(max_length=100, blank=True)
    data_realizacao = models.DateField(null=True, blank=True)
    lido_em = models.DateTimeField()

    class Meta:
        indexes = [models.Index(fields=["cnpj", "modulo"]), models.Index(fields=["ano"])]


class ChamadoSuporte(models.Model):
    """
    Chamado atendido pelo suporte (abas "Chamados Suporte - AAAA"). Uso interno. Por LGPD não guarda o nome
    de quem abriu o chamado nem as descrições ("O que foi", "Como foi resolvido").
    """

    ano = models.PositiveSmallIntegerField()
    linha = models.PositiveIntegerField(help_text="Linha na aba (identifica o chamado na leitura)")
    numero = models.CharField(max_length=20, blank=True)
    status = models.CharField(max_length=40, blank=True)
    instituicao = models.CharField(max_length=255, blank=True, help_text="Como está escrito na planilha")
    demanda = models.CharField(max_length=60, blank=True)
    categoria = models.CharField(max_length=150, blank=True)
    data_inicial = models.DateField(null=True, blank=True)
    data_final = models.DateField(null=True, blank=True)
    minutos = models.PositiveIntegerField(null=True, blank=True, help_text="Tempo total do chamado")
    lido_em = models.DateTimeField()

    class Meta:
        indexes = [models.Index(fields=["data_inicial"]), models.Index(fields=["instituicao"])]


class CorrespondenciaInstituicao(models.Model):
    """Nome da instituição como é escrito nos chamados -> empresa do SOC (a equipe define uma vez)."""

    nome_busca = models.CharField(max_length=255, unique=True)
    nome = models.CharField(max_length=255)
    empresa_codigo = models.CharField(max_length=20, blank=True)
    nao_cliente = models.BooleanField(default=False, help_text="Não é empresa cliente (ex.: clínica parceira)")
    definido_por = models.ForeignKey("auth.User", on_delete=models.SET_NULL, null=True, related_name="+")
    atualizado_em = models.DateTimeField(auto_now=True)


class UsuarioSoc(models.Model):
    """
    Login do SOC (Exporta Dados 208599 "Pessoas/Usuários"), com o último acesso - para achar quem pode ser
    inativado. Regravado inteiro a cada leitura (comando auditar_usuarios_soc). Uso interno: só a equipe vê.
    """

    codigo = models.CharField(max_length=20, unique=True, help_text="CD_USUARIO")
    login = models.CharField(max_length=150, blank=True)
    nome = models.CharField(max_length=255, blank=True)
    email = models.CharField(max_length=255, blank=True)
    ultimo_acesso = models.DateField(null=True, blank=True, help_text="Vazio = nunca acessou")
    usuario_ativo = models.BooleanField(default=True)
    todas_empresas = models.BooleanField(default=False)
    login_automatico = models.BooleanField(default=False, help_text="Login gerado pelo SOC (nome + timestamp)")
    empresas_lidas = models.BooleanField(default=False, help_text="As empresas de acesso foram lidas nesta rodada")
    lido_em = models.DateTimeField()

    class Meta:
        verbose_name = "usuário do SOC"
        verbose_name_plural = "usuários do SOC"

    def __str__(self):
        return f"{self.login} ({self.codigo})"


class UsuarioSocEmpresa(models.Model):
    """Empresa que o usuário do SOC acessa (Exporta Dados 221841). Vazio para quem acessa todas."""

    usuario = models.ForeignKey(UsuarioSoc, on_delete=models.CASCADE, related_name="empresas")
    empresa_codigo = models.CharField(max_length=20)
    empresa_nome = models.CharField(max_length=255, blank=True)
    empresa_ativa = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["usuario", "empresa_codigo"], name="usuario_soc_empresa_unica")]
        indexes = [models.Index(fields=["empresa_codigo"])]


class ContatoUnidade(models.Model):
    """
    E-mail de um responsável vinculado a uma unidade: preenche o "Para" do envio da convocação.
    Uma unidade pode ter vários e-mails e o mesmo e-mail pode estar em várias unidades.
    """

    empresa_codigo = models.CharField(max_length=20)
    unidade_codigo = models.CharField(max_length=255, help_text="Código da unidade (ou o nome, quando não achada no cadastro)")
    email = models.CharField(max_length=254)
    criado_por = models.ForeignKey("auth.User", on_delete=models.SET_NULL, null=True, related_name="+")
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["empresa_codigo", "unidade_codigo", "email"], name="contato_unidade_unico")]

    def __str__(self):
        return f"{self.empresa_codigo}/{self.unidade_codigo} -> {self.email}"


class Prestador(models.Model):
    """
    Clínica/prestador cadastrado no SOC - Exporta Dados 222802 (ativos). Só o necessário para escolher o
    prestador do atendimento in company: nada de CNPJ, banco, PIX ou contato.
    """

    codigo = models.CharField(max_length=20, unique=True)
    nome = models.CharField(max_length=255)
    razao_social = models.CharField(max_length=255, blank=True)
    cidade = models.CharField(max_length=100, blank=True)
    uf = models.CharField(max_length=2, blank=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["nome"]

    def __str__(self):
        return f"{self.nome} ({self.codigo})"


class AtendimentoInCompany(models.Model):
    """
    Atendimento in company marcado pela enfermeira: a clínica (prestador) vai até a unidade numa data e atende
    quem só tem o exame clínico pendente. O SOC não registra isso, então o cadastro é nosso; o relatório cruza
    a data e a unidade com as fichas criadas no SOC. Nada é apagado: cancelar guarda quem e quando.
    """

    empresa_codigo = models.CharField(max_length=20)
    unidade_codigo = models.CharField(max_length=255, help_text="Código da unidade (ou o nome, quando não achada no cadastro)")
    unidade_nome = models.CharField(max_length=255)
    data = models.DateField()
    prestador_codigo = models.CharField(max_length=20, blank=True, help_text="Vazio = clínica digitada, fora do cadastro do SOC")
    prestador_nome = models.CharField(max_length=255)
    observacao = models.TextField(blank=True)
    criado_por = models.ForeignKey("auth.User", on_delete=models.SET_NULL, null=True, related_name="+")
    criado_em = models.DateTimeField(auto_now_add=True)
    cancelado_em = models.DateTimeField(null=True, blank=True)
    cancelado_por = models.ForeignKey("auth.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    # Leituras do SOC (fichas, exames e parecer) feitas depois da data do atendimento; o relatório só é confiável com 2 ou mais
    sincronizacoes = models.PositiveSmallIntegerField(default=0)
    sincronizado_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["empresa_codigo", "data"]), models.Index(fields=["prestador_nome", "data"])]
        ordering = ["-data", "unidade_nome"]

    def __str__(self):
        return f"{self.empresa_codigo}/{self.unidade_nome} {self.data} - {self.prestador_nome}"


class ContagemEmpresa(models.Model):
    """ Número de vidas de cada empresa na contagem do mês - Exporta Dados 193434 (só CSV/XML: não aceita JSON)"""

    empresa_codigo = models.CharField(max_length=20)
    mes = models.DateField(help_text="Primeiro dia do mês da contagem")
    nome = models.CharField(max_length=200, blank=True)
    cnpj = models.CharField(max_length=20, blank=True)
    numero_vidas = models.PositiveIntegerField(default=0)
    obtido_em = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["empresa_codigo", "mes"], name="contagem_empresa_unica")]


class ContagemVida(models.Model):
    """
    Funcionário da contagem de vidas do mês (Exporta Dados 222914): a base do faturamento. Inclui quem foi
    inativado perto da contagem. Nome sim (a conciliação é nominal); CPF não é gravado.
    """

    empresa_codigo = models.CharField(max_length=20)
    mes = models.DateField(help_text="Primeiro dia do mês da contagem")
    funcionario_codigo = models.CharField(max_length=20)
    nome = models.CharField(max_length=200)
    unidade_codigo = models.CharField(max_length=20, blank=True)
    unidade_nome = models.CharField(max_length=200, blank=True)
    situacao = models.CharField(max_length=30, blank=True)
    data_admissao = models.DateField(null=True, blank=True)
    data_inativacao = models.DateField(null=True, blank=True)
    obtido_em = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["empresa_codigo", "mes", "funcionario_codigo"], name="contagem_vida_unica")]
        indexes = [models.Index(fields=["mes", "empresa_codigo"])]


# --- Cadastro de contatos das unidades (substitui a planilha do Apps Script) ---------------------------------------
# Hierarquia: Uniao -> Empresa (= Associação, vem do SOC) -> Unidade (vem do SOC) -> Vinculo <- Pessoa.
# Os campos *_busca guardam o texto sem acento e em minúsculo (core.contatos.normalizar): é o que a busca usa (SQLite
# não tem unaccent). `versao` é o controle de concorrência: o PATCH envia a versão lida; se não bater, a API responde 409.


class Uniao(models.Model):
    """União (ex.: UX1, UX8, UX2). Agrupa as empresas do SOC (Associações)."""

    nome = models.CharField(max_length=200)
    nome_busca = models.CharField(max_length=200, unique=True)

    class Meta:
        verbose_name = "união"
        verbose_name_plural = "uniões"
        ordering = ["nome"]

    def __str__(self):
        return self.nome


class Funcao(models.Model):
    """Cargo/função do contato na unidade (catálogo, para não criar variações de grafia)."""

    nome = models.CharField(max_length=200)
    nome_busca = models.CharField(max_length=200, unique=True)

    class Meta:
        verbose_name = "função"
        verbose_name_plural = "funções"
        ordering = ["nome"]

    def __str__(self):
        return self.nome


class Pessoa(models.Model):
    """
    Quem recebe/responde pela unidade. Existe UMA vez e se liga a várias unidades por Vinculo. A chave é o e-mail
    normalizado (core.contatos.email_normalizado). Contato genérico (rh.ax1@..., financeiro@...) usa tipo GENERICO:
    o nome não é de pessoa e segue a convenção "[Setor] – [Sigla]".
    """

    PESSOAL, GENERICO = "PESSOAL", "GENERICO"
    TIPOS = [(PESSOAL, "Pessoal"), (GENERICO, "Genérico (setor)")]

    nome = models.CharField(max_length=200)
    nome_busca = models.CharField(max_length=200, db_index=True)
    email = models.EmailField(max_length=254, unique=True, help_text="Sempre normalizado (minúsculo, sem espaços)")
    telefone = models.CharField(max_length=30, blank=True)
    tipo = models.CharField(max_length=10, choices=TIPOS, default=PESSOAL)
    ativa = models.BooleanField(default=True)
    versao = models.PositiveIntegerField(default=1)
    atualizado_em = models.DateTimeField(auto_now=True)
    atualizado_por = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["nome_busca"]

    def __str__(self):
        return f"{self.nome} <{self.email}>"


class Vinculo(models.Model):
    """A pessoa numa unidade, com uma função. Quem responde por vários locais tem vários vínculos."""

    ATIVO, INATIVO = "ATIVO", "INATIVO"
    STATUS = [(ATIVO, "Ativo"), (INATIVO, "Inativo")]

    pessoa = models.ForeignKey(Pessoa, on_delete=models.CASCADE, related_name="vinculos")
    unidade = models.ForeignKey(Unidade, on_delete=models.PROTECT, related_name="vinculos")
    funcao = models.ForeignKey(Funcao, on_delete=models.PROTECT, related_name="vinculos")
    status = models.CharField(max_length=10, choices=STATUS, default=ATIVO)
    versao = models.PositiveIntegerField(default=1)
    atualizado_em = models.DateTimeField(auto_now=True)
    atualizado_por = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["pessoa", "unidade", "funcao"], name="vinculo_unico")]
        indexes = [models.Index(fields=["unidade", "status"])]

    def __str__(self):
        return f"{self.pessoa.nome} - {self.unidade.nome} ({self.funcao.nome})"


class LogContato(models.Model):
    """
    Histórico campo a campo das alterações de contatos. Só inserção: não se edita nem se apaga um registro
    (save/delete bloqueados aqui e no admin). `usuario` vazio = ação do sistema (ex.: migração da planilha).
    """

    data = models.DateTimeField(auto_now_add=True, db_index=True)
    usuario = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    acao = models.CharField(max_length=30, help_text="INCLUSÃO, ATUALIZAÇÃO, INATIVAÇÃO, REATIVAÇÃO, MIGRAÇÃO...")
    objeto = models.CharField(max_length=20, help_text="pessoa ou vinculo")
    objeto_id = models.PositiveIntegerField()
    campo = models.CharField(max_length=60, blank=True)
    valor_anterior = models.TextField(blank=True)
    valor_novo = models.TextField(blank=True)

    class Meta:
        ordering = ["-data", "-id"]
        indexes = [models.Index(fields=["objeto", "objeto_id"])]

    def save(self, *args, **kwargs):
        if self.pk:
            raise PermissionError("O histórico de contatos não pode ser alterado.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("O histórico de contatos não pode ser apagado.")


class ImportacaoContatos(models.Model):
    """
    Importação em massa de contatos (planilha modelo) em duas etapas: o envio gera a PRÉVIA (nada é gravado) e só a
    confirmação grava. Guarda as linhas lidas e o resultado, para auditoria e para a confirmação não depender de
    reenviar o arquivo.
    """

    PREVIA, CONFIRMADA, ERRO = "PREVIA", "CONFIRMADA", "ERRO"
    STATUS = [(PREVIA, "Prévia"), (CONFIRMADA, "Confirmada"), (ERRO, "Com erros")]

    nome_arquivo = models.CharField(max_length=255)
    usuario = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    status = models.CharField(max_length=10, choices=STATUS, default=PREVIA)
    linhas = models.JSONField(default=list, help_text="Linhas válidas lidas da planilha")
    previa = models.JSONField(default=dict)
    resultado = models.JSONField(default=dict, blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    confirmado_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-criado_em"]


# ----------------------------------------------------------------- Homologação: treinamentos e acompanhamento
# As unidades são as do SOC, guardadas por código (como no resto do sistema): a sincronização não apaga nada daqui.
# Registro errado não se apaga: é cancelado, e fica quem cancelou e quando.

class Treinamento(models.Model):
    """Cadastro dos treinamentos que o Suporte aplica. A exigência muda conforme o tipo da empresa (Empresa.tipo)."""

    OBRIGATORIO, OPCIONAL, NAO_SE_APLICA = "obrigatorio", "opcional", "nao"
    EXIGENCIAS = [(OBRIGATORIO, "Obrigatório"), (OPCIONAL, "Opcional"), (NAO_SE_APLICA, "Não se aplica")]

    nome = models.CharField(max_length=150, unique=True)
    hospital = models.CharField("Hospital", max_length=12, choices=EXIGENCIAS, default=OBRIGATORIO)
    sede = models.CharField("Sede administrativa", max_length=12, choices=EXIGENCIAS, default=OBRIGATORIO)
    ativo = models.BooleanField(default=True, help_text="Desmarcado: não aparece para registrar nem é exigido")
    ordem = models.PositiveSmallIntegerField(default=100)
    # A frente do fluxo que o treinamento ensina (as chaves vêm da antiga planilha e valem também para a importação dela).
    # Ligado a um módulo do SOC, o treinamento registrado deixa o módulo 30 dias "em implantação" (core/frentes.py).
    MODULOS = [("carga", "Carga inicial"), ("questionario", "Questionários digitais"), ("exames", "Exames"), ("epi", "EPI"),
               ("ordens_servico", "Ordem de serviço"), ("plano_acao", "Plano de ação"), ("treinamentos", "Treinamentos"),
               ("meusoc", "Meu SOC (atestados)"), ("evidencias", "Gestão de evidências")]
    modulo = models.CharField("frente que ensina", max_length=30, blank=True, choices=MODULOS,
                              help_text="Liga o treinamento à frente da ficha da unidade")

    class Meta:
        verbose_name = "treinamento"
        verbose_name_plural = "treinamentos"
        ordering = ["ordem", "nome"]

    def __str__(self):
        return self.nome


class DispensaTreinamento(models.Model):
    """Treinamento que não se aplica a uma unidade específica: fica fora da conta dela. Desfazer só marca como cancelado."""

    treinamento = models.ForeignKey(Treinamento, on_delete=models.CASCADE, related_name="dispensas")
    empresa_codigo = models.CharField("Código da empresa", max_length=20)
    unidade_codigo = models.CharField("Código da unidade", max_length=20)
    criado_por = models.ForeignKey("auth.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    criado_em = models.DateTimeField(auto_now_add=True, null=True)  # vazio = marcado antes de guardar a data
    cancelado_por = models.ForeignKey("auth.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    cancelado_em = models.DateTimeField("desfeito em", null=True, blank=True)

    class Meta:
        verbose_name = "treinamento que não se aplica à unidade"
        verbose_name_plural = "treinamentos que não se aplicam a unidades"
        constraints = [models.UniqueConstraint(fields=["treinamento", "empresa_codigo", "unidade_codigo"],
                                               condition=models.Q(cancelado_em__isnull=True), name="dispensa_ativa_unica")]

    def __str__(self):
        return f"{self.treinamento} - unidade {self.empresa_codigo}/{self.unidade_codigo}"



class Cancelavel(models.Model):
    empresa_codigo = models.CharField(max_length=20)
    unidade_codigo = models.CharField(max_length=20)
    criado_por = models.ForeignKey("auth.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    criado_em = models.DateTimeField(auto_now_add=True)
    cancelado_por = models.ForeignKey("auth.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    cancelado_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        abstract = True


class RegistroTreinamento(Cancelavel):
    NOVO, REVISAO = "novo", "revisao"
    TIPOS = [(NOVO, "Novo"), (REVISAO, "Revisão")]

    treinamento = models.ForeignKey(Treinamento, on_delete=models.PROTECT, related_name="registros")
    data = models.DateField()
    instrutor = models.CharField(max_length=150, blank=True)
    participantes = models.JSONField(default=list, blank=True)
    tipo = models.CharField(max_length=10, choices=TIPOS, default=NOVO)
    horario = models.TimeField("horário", null=True, blank=True)
    da_planilha = models.BooleanField(default=False, help_text="Veio da antiga planilha (sem a lista de participantes)")

    class Meta:
        verbose_name = "treinamento realizado"
        verbose_name_plural = "treinamentos realizados"
        ordering = ["-data", "-id"]
        indexes = [models.Index(fields=["empresa_codigo", "unidade_codigo"])]


class CartaoAsana(models.Model):
    """O cartão de uma chamada no Asana. A Central só envia: o que mudar lá não volta para cá."""

    gid = models.CharField("código no Asana", max_length=40, blank=True)
    coluna = models.CharField(max_length=40, blank=True)
    projeto_pessoa = models.CharField(max_length=40, blank=True)
    responsavel = models.CharField(max_length=254, blank=True)
    # Comprovantes já enviados: {id do comprovante: [código do anexo no Asana, é imagem]}
    anexos = models.JSONField(default=dict, blank=True)
    # Pendente = o que está na Central ainda não chegou ao Asana
    pendente = models.BooleanField(default=True)
    erro = models.CharField(max_length=300, blank=True)
    enviando_em = models.DateTimeField(null=True, blank=True)
    enviado_em = models.DateTimeField(null=True, blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "cartão no Asana"
        verbose_name_plural = "cartões no Asana"


class PessoaAsana(models.Model):
    """Quem realiza treinamento: o e-mail dela no Asana e o projeto de atividades onde o cartão também aparece."""

    usuario = models.OneToOneField("auth.User", on_delete=models.CASCADE, related_name="asana", verbose_name="pessoa")
    email = models.EmailField("e-mail no Asana", blank=True, help_text="Em branco: usa o e-mail do cadastro da pessoa.")
    projeto = models.CharField("código do projeto de atividades", max_length=40, blank=True,
                               help_text="O número do projeto no Asana. O cartão aparece nele e no de implantações.")

    class Meta:
        verbose_name = "pessoa no Asana"
        verbose_name_plural = "pessoas no Asana"

    def __str__(self):
        return self.usuario.get_full_name() or self.usuario.username


class PrevisaoTreinamento(Cancelavel):
    """Data marcada para um treinamento numa unidade. Marcar de novo cancela a anterior, que fica guardada."""

    treinamento = models.ForeignKey(Treinamento, on_delete=models.PROTECT, related_name="previsoes")
    data = models.DateField("data prevista")
    ano = models.PositiveSmallIntegerField(editable=False)
    instrutor = models.CharField("quem vai realizar", max_length=150)
    horario = models.TimeField("horário", null=True, blank=True)
    # Preenchido = a unidade confirmou a data: na agenda ela aparece como "Agendado"
    confirmada_em = models.DateTimeField(null=True, blank=True)
    confirmada_por = models.ForeignKey("auth.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    cartao = models.ForeignKey(CartaoAsana, on_delete=models.SET_NULL, null=True, blank=True, related_name="previsoes")

    class Meta:
        verbose_name = "previsão de treinamento"
        verbose_name_plural = "previsões de treinamento"
        ordering = ["data", "id"]
        constraints = [models.UniqueConstraint(fields=["empresa_codigo", "unidade_codigo", "treinamento", "ano"],
                                               condition=models.Q(cancelado_em__isnull=True), name="previsao_unica")]

    def save(self, *args, **kwargs):
        self.ano = self.data.year
        super().save(*args, **kwargs)


class Autoria(Cancelavel):
    """Nome e área ficam como eram no dia do registro."""

    autor = models.CharField(max_length=150)
    area = models.CharField(max_length=12, choices=AREAS_ATUACAO, blank=True)
    data = models.DateField()

    class Meta:
        abstract = True


class EtapaAcompanhamento(Autoria):
    """Situação registrada por uma área na ficha da unidade."""

    REALIZADO, PENDENTE = "realizado", "pendente"
    RESULTADOS = [(REALIZADO, "Realizado"), (PENDENTE, "Pendente")]

    resultado = models.CharField(max_length=10, choices=RESULTADOS)
    observacao = models.TextField()
    proximo_passo = models.CharField(max_length=255, blank=True)
    responsavel = models.CharField(max_length=150, blank=True)
    sobre_uso = models.BooleanField(default=False, help_text="Confirma (ou nega) o uso do SOC pela unidade")

    class Meta:
        ordering = ["-data", "-id"]
        indexes = [models.Index(fields=["empresa_codigo", "unidade_codigo"])]


class RegistroAcompanhamento(Autoria):
    """Nota, contato (e-mail, WhatsApp, ligação), mudança de nível ou de etapa do pipeline."""

    NOTA, ATIVIDADE, NIVEL, PIPELINE = "nota", "atividade", "nivel", "pipeline"
    TIPOS = [(NOTA, "Nota"), (ATIVIDADE, "Atividade"), (NIVEL, "Nível"), (PIPELINE, "Pipeline")]

    tipo = models.CharField(max_length=10, choices=TIPOS)
    texto = models.TextField()
    metodo = models.CharField(max_length=20, blank=True)
    frente = models.CharField(max_length=20, blank=True, help_text="Frente da ficha a que o contato se refere (core/frentes.py)")
    valor = models.PositiveSmallIntegerField(null=True, blank=True, help_text="Nível (1 a 4) ou posição no pipeline (0 a 4)")

    class Meta:
        ordering = ["-data", "-id"]
        indexes = [models.Index(fields=["empresa_codigo", "unidade_codigo"])]


class PassoFrente(Autoria):
    """
    Um passo de uma frente da ficha marcado como feito (core/frentes.py). Desmarcar é cancelar: nada é apagado.
    Passo que o sistema encontra sozinho (core/achados.py) só vale depois que alguém confirma: aí `origem` e `achado`
    guardam de onde veio e o que foi encontrado. Se o dado some depois, o passo continua marcado com `sumiu_em`.
    """

    ORIGENS = [("soc", "SOC"), ("socged", "SOCGED"), ("meusoc", "Meu SOC"), ("questionarios", "tela Questionários")]

    frente = models.CharField(max_length=20)
    passo = models.CharField(max_length=30)
    origem = models.CharField(max_length=20, choices=ORIGENS, blank=True, help_text="Vazio: marcado à mão")
    achado = models.CharField(max_length=200, blank=True, help_text="O que o sistema tinha encontrado ao confirmar")
    sumiu_em = models.DateTimeField(null=True, blank=True, help_text="Quando o dado confirmado deixou de ser encontrado")

    class Meta:
        ordering = ["-data", "-id"]
        indexes = [models.Index(fields=["empresa_codigo", "unidade_codigo"])]


class ArmazenamentoAnexos(FileSystemStorage):
    """Lê a pasta de ANEXOS_DIR a cada uso (os testes a trocam por uma temporária)."""

    @property
    def base_location(self):
        return settings.ANEXOS_DIR

    @property
    def location(self):
        return os.path.abspath(self.base_location)


def armazenamento_anexos():
    return ArmazenamentoAnexos()


class AnexoAcompanhamento(models.Model):
    registro = models.ForeignKey(RegistroAcompanhamento, on_delete=models.CASCADE, related_name="anexos")
    nome = models.CharField(max_length=200)
    arquivo = models.FileField(upload_to="%Y/%m", storage=armazenamento_anexos)


class ComprovanteTreinamento(models.Model):
    """
    Print da chamada (ou PDF) que prova o treinamento. Um arquivo vale para vários registros: os treinamentos e as
    unidades da mesma chamada. Retirar é cancelar: o arquivo continua guardado.
    """

    registros = models.ManyToManyField(RegistroTreinamento, related_name="comprovantes")
    nome = models.CharField(max_length=200)
    arquivo = models.FileField(upload_to="comprovantes/%Y/%m", storage=armazenamento_anexos)
    criado_por = models.ForeignKey("auth.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    criado_em = models.DateTimeField(auto_now_add=True)
    cancelado_por = models.ForeignKey("auth.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    cancelado_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "comprovante de treinamento"
        verbose_name_plural = "comprovantes de treinamento"


class Carteira(models.Model):
    """Empresas e unidades que uma dupla acompanha junta; o filtro "Minha carteira" do site (core/carteira.py)."""
    nome = models.CharField("Nome", max_length=80, unique=True)
    usuarios = models.ManyToManyField("auth.User", verbose_name="Pessoas", blank=True, related_name="carteiras")
    empresas = models.ManyToManyField(Empresa, verbose_name="Empresas inteiras", blank=True, related_name="carteiras")
    unidades = models.ManyToManyField(Unidade, verbose_name="Unidades", blank=True, related_name="carteiras",
                                      help_text="Só quando a carteira não leva a empresa inteira")

    class Meta:
        ordering = ["nome"]
        verbose_name = "carteira"
        verbose_name_plural = "carteiras"

    def __str__(self):
        return self.nome

def _opcoes(*textos):
    return [(texto, texto) for texto in textos]


class AcompanhamentoQuestionario(models.Model):
    """
    O que a equipe anota sobre um questionário. Fica separado de Questionario porque o robô regrava aquele.
    """

    VALIDACOES = _opcoes("Não verificado", "Em verificação", "Validado", "Inconsistência identificada")
    REAPLICACOES = _opcoes("Não avaliado", "Não necessária", "Reaplicação necessária", "Reaplicação realizada")
    ETAPAS = _opcoes("A iniciar", "Sensibilização", "Em aplicação", "Em análise", "Plano de ação", "Concluído")
    PLANOS = _opcoes("Não iniciado", "Em andamento", "Preventivo", "Preventivo + Corretivo")
    PRIORIDADES = [("P1", "P1 – Alta"), ("P2", "P2 – Média"), ("P3", "P3 – Baixa")]

    empresa_codigo = models.CharField(max_length=20)
    codigo = models.CharField("código do questionário", max_length=20)
    # As escolhas começam em branco (None ou ""): ninguém respondeu ainda
    prorrogado = models.BooleanField(null=True, blank=True)
    data_reenvio = models.DateField(null=True, blank=True)
    acompanhado = models.BooleanField(null=True, blank=True)
    responsavel_campo = models.CharField(max_length=150, blank=True)
    contato_campo = models.CharField(max_length=150, blank=True)
    responsavel_unidade = models.CharField(max_length=150, blank=True)
    validacao = models.CharField(max_length=40, choices=VALIDACOES, blank=True)
    reaplicacao = models.CharField(max_length=40, choices=REAPLICACOES, blank=True)
    status = models.CharField(max_length=40, choices=ETAPAS, blank=True)
    plano = models.CharField(max_length=40, choices=PLANOS, blank=True)
    prioridade = models.CharField(max_length=2, choices=PRIORIDADES, blank=True)
    motivo = models.TextField(blank=True)
    proxima_acao = models.TextField(blank=True)
    prazo = models.DateField(null=True, blank=True)
    atualizado_por = models.ForeignKey("auth.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "acompanhamento de questionário"
        verbose_name_plural = "acompanhamentos de questionários"
        constraints = [models.UniqueConstraint(fields=["empresa_codigo", "codigo"], name="acompanhamento_questionario_unico")]


class AlteracaoQuestionario(models.Model):
    """Uma mudança num campo do acompanhamento: quem, quando, o valor de antes e o novo (como aparecem na tela)."""

    acompanhamento = models.ForeignKey(AcompanhamentoQuestionario, on_delete=models.CASCADE, related_name="alteracoes")
    campo = models.CharField(max_length=30, help_text="Nome do campo no banco")
    antes = models.TextField(blank=True)
    depois = models.TextField(blank=True)
    autor = models.CharField(max_length=150)
    usuario = models.ForeignKey("auth.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-criado_em", "-id"]
        verbose_name = "alteração de questionário"
        verbose_name_plural = "alterações de questionários"


class RegistroQuestionario(models.Model):
    """Um contato ou nota do histórico. Nada é apagado: só marcado como cancelado."""

    TIPOS = _opcoes("E-mail", "WhatsApp", "Ligação", "Nota")  # Nota não conta como contato

    acompanhamento = models.ForeignKey(AcompanhamentoQuestionario, on_delete=models.CASCADE, related_name="registros")
    tipo = models.CharField(max_length=10, choices=TIPOS)
    data = models.DateField()
    com = models.CharField("falou com", max_length=150, blank=True)
    resumo = models.TextField()
    autor = models.CharField(max_length=150)  # o nome como era no dia
    criado_por = models.ForeignKey("auth.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    criado_em = models.DateTimeField(auto_now_add=True)
    editado_em = models.DateTimeField(null=True, blank=True)
    cancelado_por = models.ForeignKey("auth.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    cancelado_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-data", "-id"]


class AnexoQuestionario(models.Model):
    registro = models.ForeignKey(RegistroQuestionario, on_delete=models.CASCADE, related_name="anexos")
    nome = models.CharField(max_length=200)
    arquivo = models.FileField(upload_to="questionarios/%Y/%m", storage=armazenamento_anexos)


class _RegistroSoAcrescenta(models.QuerySet):
    """O registro de acessos só cresce: nada se altera nem se apaga por aqui. A limpeza dos vencidos é `apagar_vencidos`."""

    def update(self, **campos):
        raise PermissionError("O registro de acessos não pode ser alterado.")

    def delete(self):
        raise PermissionError("O registro de acessos não pode ser apagado.")


class RegistroAcesso(models.Model):
    """
    Quem entrou, consultou, exportou ou mudou acessos, e quando. Nunca guarda o dado consultado (nome, CPF,
    conteúdo de planilha): só a ação, a tela, a empresa/unidade, os filtros permitidos e o tamanho do arquivo.
    Guardado por 12 meses (core/registro_acessos.py).
    """

    ENTROU, SAIU, RECUSADO, ABRIU, EXPORTOU, ALTEROU_ACESSO = "entrou", "saiu", "recusado", "abriu", "exportou", "alterou_acesso"
    ACOES = [(ENTROU, "Entrou"), (SAIU, "Saiu"), (RECUSADO, "Login recusado"), (ABRIU, "Abriu"), (EXPORTOU, "Exportou"),
             (ALTEROU_ACESSO, "Alterou acesso")]

    criado_em = models.DateTimeField(auto_now_add=True, db_index=True)
    usuario = models.CharField(max_length=150, db_index=True)  # o login como era no dia (vale também para quem foi apagado)
    acao = models.CharField(max_length=15, choices=ACOES, db_index=True)
    o_que = models.CharField(max_length=200)
    empresa_codigo = models.CharField(max_length=20, blank=True, db_index=True)
    unidade_codigo = models.CharField(max_length=20, blank=True)
    detalhe = models.CharField(max_length=300, blank=True)
    endereco = models.GenericIPAddressField(null=True, blank=True)

    objects = _RegistroSoAcrescenta.as_manager()

    class Meta:
        ordering = ["-criado_em", "-id"]
        verbose_name = "registro de acesso"
        verbose_name_plural = "registros de acessos"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise PermissionError("O registro de acessos não pode ser alterado.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("O registro de acessos não pode ser apagado.")

# ----------------------------------------------------------------- Presença em treinamento (planilha do Suporte)

class CampoInstitucional(models.Model):
    """Campo institucional (AY1, AX1, AX4...): a sigla que vem na coluna CAMPO da planilha."""

    sigla = models.CharField(max_length=30, unique=True)
    nome = models.CharField(max_length=200, blank=True, help_text="Nome por extenso, impresso na capa do relatório")
    uniao = models.ForeignKey(Uniao, null=True, blank=True, on_delete=models.SET_NULL, related_name="campos_presenca",
                              help_text="Para o filtro por união (a mesma lista de uniões dos Contatos)")
    emails = models.TextField("e-mails do relatório", blank=True,
                              help_text="Quem recebe o relatório deste campo, separados por vírgula")

    class Meta:
        verbose_name = "campo institucional"
        verbose_name_plural = "campos institucionais"
        ordering = ["sigla"]

    def __str__(self):
        return self.sigla


class PresencaPlanilha(models.Model):
    """Uma presença (pessoa + data + treinamento) da planilha do Suporte. O CPF é guardado só em dígitos."""

    chave = models.CharField(max_length=40, unique=True)
    linha = models.PositiveIntegerField(default=0, help_text="Número da linha na planilha (só para conferência)")
    data = models.DateField(null=True, blank=True)
    nome = models.CharField(max_length=200, blank=True)
    cpf = models.CharField(max_length=14, blank=True)
    campo = models.CharField(max_length=30, blank=True)
    unidade = models.CharField(max_length=255, blank=True)
    profissional = models.CharField(max_length=200, blank=True)
    treinamento = models.CharField(max_length=255, blank=True)
    area = models.CharField(max_length=30, blank=True)
    tipo_unidade = models.CharField(max_length=100, blank=True)
    primeira_leitura = models.DateTimeField()
    lida_em = models.DateTimeField()
    removido_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "presença da planilha do Suporte"
        verbose_name_plural = "presenças da planilha do Suporte"
        indexes = [models.Index(fields=["campo", "data"]), models.Index(fields=["data"])]

    def __str__(self):
        return f"{self.nome} - {self.treinamento} ({self.data})"


class EnvioPresenca(models.Model):
    """E-mail do relatório de presença enviado (ou tentado) a um campo. O PDF não é guardado."""

    campo = models.CharField(max_length=30)
    inicio = models.DateField(null=True, blank=True)
    fim = models.DateField(null=True, blank=True)
    remetente = models.CharField(max_length=254)
    destinatarios = models.TextField()
    copia = models.TextField(blank=True)
    assunto = models.CharField(max_length=255)
    corpo = models.TextField()
    registros = models.PositiveIntegerField(default=0)
    teste = models.BooleanField(default=False)
    enviado_por = models.ForeignKey("auth.User", on_delete=models.SET_NULL, null=True, related_name="+")
    enviado_em = models.DateTimeField(auto_now_add=True)
    sucesso = models.BooleanField(default=False)
    erro = models.TextField(blank=True)

    class Meta:
        verbose_name = "e-mail de presença enviado"
        verbose_name_plural = "e-mails de presença enviados"
        ordering = ["-enviado_em"]

    def __str__(self):
        return f"{self.campo} -> {self.destinatarios} ({self.enviado_em:%d/%m/%Y})"


class FiltroPresenca(models.Model):
    """Filtro do relatório que a pessoa salvou (ex.: "AY1 - mensal"). Só ela vê."""

    usuario = models.ForeignKey("auth.User", on_delete=models.CASCADE, related_name="filtros_presenca")
    nome = models.CharField(max_length=80)
    filtros = models.JSONField(default=dict)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["usuario", "nome"], name="filtro_presenca_unico")]
        ordering = ["nome"]



class CoberturaRisco(models.Model):
    """
    Por unidade: quantos cargos ativos têm risco aplicado (Exporta Dados 226291, "Hierarquia da Empresa Por Riscos").
    Só contadores e os cargos que ainda não têm risco: nenhum dado de pessoas. Lido todo dia (sincronizar_riscos).
    """

    empresa_codigo = models.CharField(max_length=20)
    unidade_codigo = models.CharField(max_length=20)
    unidade_nome = models.CharField(max_length=255, blank=True)
    usa_ghe = models.BooleanField(default=False)
    cargos_ativos = models.PositiveIntegerField(default=0)
    cargos_com_risco = models.PositiveIntegerField(default=0)
    ghes_ativos = models.PositiveIntegerField("GHEs ativos da empresa", null=True, blank=True,
                                              help_text="Da empresa toda (Exporta Dados 207666). Vazio se ainda não foi lido")
    sem_risco = models.JSONField(default=list, blank=True, help_text='[{"setor": "...", "cargo": "..."}] dos cargos ativos sem risco')
    lido_em = models.DateTimeField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["empresa_codigo", "unidade_codigo"], name="cobertura_risco_unica")]
        verbose_name = "cobertura de riscos da unidade"
        verbose_name_plural = "cobertura de riscos das unidades"


class PainelGrafico(models.Model):
    """Como um gráfico do painel de treinamentos foi salvo para todos. Sem linha aqui = o desenho original da tela."""

    chave = models.CharField(max_length=30, unique=True)
    config = models.JSONField(default=dict)
    atualizado_por = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "gráfico salvo do painel"
        verbose_name_plural = "gráficos salvos do painel"

    def __str__(self):
        return self.chave


class Aviso(models.Model):
    """Recado escrito pela equipe, mostrado no sino. Nada é apagado: o retirado continua guardado."""
    EQUIPE, TODOS = "equipe", "todos"
    PUBLICOS = [(EQUIPE, "Equipe"), (TODOS, "Todos os usuários")]

    titulo = models.CharField("título", max_length=100)
    texto = models.TextField("mensagem", blank=True)
    publico = models.CharField("para quem", max_length=6, choices=PUBLICOS, default=EQUIPE)
    manutencao = models.BooleanField("manutenção", default=False, help_text="Também aparece numa faixa no topo, até o fim")
    inicio = models.DateTimeField(null=True, blank=True)
    fim = models.DateTimeField(null=True, blank=True)
    criado_por = models.ForeignKey("auth.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    criado_em = models.DateTimeField(auto_now_add=True)
    retirado_por = models.ForeignKey("auth.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    retirado_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-criado_em", "-id"]


class AvisoLido(models.Model):
    """O que cada pessoa já viu no sino. A chave identifica o recado ou o aviso automático."""
    usuario = models.ForeignKey("auth.User", on_delete=models.CASCADE, related_name="+")
    chave = models.CharField(max_length=80)
    lido_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["usuario", "chave"], name="aviso_lido_uma_vez")]


class FotoUsuario(models.Model):
    """
    Foto que a própria pessoa envia para o canto da tela. Fica no banco (cifrado e dentro da cópia de segurança),
    já reduzida e sem os dados escondidos da imagem (core/views_topo.py). Só a dona da foto a recebe de volta.
    """

    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="foto")
    imagem = models.BinaryField()
    atualizada_em = models.DateTimeField(auto_now=True)


class Instituicao(models.Model):
    """Linha da lista de instituições acompanhadas (core/instituicoes.py). Pode juntar mais de um CNPJ."""

    nome = models.CharField(max_length=200)
    associacao = models.CharField("associação", max_length=30, blank=True)
    chave = models.CharField(max_length=240, unique=True, editable=False)  # associação e nome sem acento: não repete
    cnpjs = models.TextField("CNPJs", blank=True,
                             help_text="Um por linha. As unidades do SOC com esses CNPJs contam nesta instituição.")
    igrejas = models.BooleanField("é o grupo de igrejas", default=False,
                                  help_text="Recebe as igrejas da Associação informada acima.")
    acompanhar = models.BooleanField("entra na contagem", default=True)
    criada_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nome"]
        verbose_name = "instituição acompanhada"
        verbose_name_plural = "instituições acompanhadas"

    def __str__(self):
        return f"{self.nome} ({self.associacao})" if self.associacao else self.nome

    def save(self, *args, **kwargs):
        if not self.chave:
            from .instituicoes import chave_de
            self.chave = chave_de(self.associacao, self.nome)
        super().save(*args, **kwargs)

    def lista_de_cnpjs(self):
        limpos = ("".join(x for x in linha if x.isdigit()) for linha in self.cnpjs.splitlines())
        return list(dict.fromkeys(c for c in limpos if c))


class UnidadeClassificada(models.Model):
    """Escolha feita à mão para uma unidade do SOC: a instituição dela, ou nenhuma ("não acompanhar")."""

    empresa_codigo = models.CharField(max_length=20)
    unidade_codigo = models.CharField(max_length=20)
    instituicao = models.ForeignKey(Instituicao, null=True, blank=True, on_delete=models.CASCADE,
                                    related_name="classificadas", verbose_name="instituição")
    por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-em", "-id"]
        verbose_name = "unidade classificada"
        verbose_name_plural = "unidades classificadas"
        constraints = [models.UniqueConstraint(fields=["empresa_codigo", "unidade_codigo"], name="unidade_classificada_uma_vez")]

    def __str__(self):
        return f"{self.empresa_codigo}/{self.unidade_codigo}"


class TreinamentoClinica(models.Model):
    """
    Treinamento de uso do sistema dado a uma clínica credenciada. Fica à parte dos treinamentos das instituições: não entra
    no painel de implantação, na agenda nem na ficha. Cancelar não apaga.
    """

    clinica_codigo = models.CharField("código do prestador no SOC", max_length=20, blank=True)
    clinica_nome = models.CharField("clínica", max_length=255)
    assunto = models.CharField(max_length=150)
    data = models.DateField()
    horario = models.TimeField("horário", null=True, blank=True)
    instrutor = models.CharField("quem realizou", max_length=150)
    participantes = models.JSONField(default=list)
    comprovante_nome = models.CharField(max_length=200, blank=True)
    comprovante = models.FileField(upload_to="comprovantes/clinicas/%Y/%m", storage=armazenamento_anexos, blank=True)
    criado_por = models.ForeignKey("auth.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    criado_em = models.DateTimeField(auto_now_add=True)
    cancelado_por = models.ForeignKey("auth.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    cancelado_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "treinamento de clínica"
        verbose_name_plural = "treinamentos de clínicas"
        ordering = ["-data", "-id"]
