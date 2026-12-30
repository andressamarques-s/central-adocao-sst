"""
Popula o banco com dados 100% FICTÍCIOS para demonstração (nada vem do SOC).

Cria empresas, unidades, funcionários e movimentação recente nos módulos (exames, EPI, atestados, treinamentos,
questionários, vacinação, estoque...), com níveis de uso diferentes: assim o painel de adoção mostra unidades
ATIVAS, em ATENÇÃO, INATIVAS e sem movimento. A semente é fixa: rodar de novo, no mesmo dia, gera os mesmos dados.

    python manage.py migrate
    python manage.py popular_dados_ficticios            # cria também o usuário demo / demo12345
    python manage.py popular_dados_ficticios --limpar   # apaga os dados de demonstração e cria de novo
"""
import random
from datetime import date, datetime, time, timedelta

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from core import demonstracao
from core.models import (AcompanhamentoQuestionario, AjusteConvocacao, AtendimentoInCompany, Aso, Atestado, AtestadoRecebido,
                         ChamadoSuporte, Compromisso, ContagemEmpresa, ContagemVida, ContatoUnidade, ConvocacaoExame,
                         CorrespondenciaInstituicao, Documento, DoseVacina, Empresa, EntregaEpi, EnvioConvocacao,
                         EtapaAcompanhamento, ExameDaFicha, Ficha, Foto, Funcao, LancamentoEstoque, Modulo, Ocorrencia,
                         PassoFrente, PerfilAcesso, Pessoa, PresencaTreinamento, Prestador, Questionario,
                         RegistroAcompanhamento, RegistroTreinamento, Treinamento, TreinamentoImplantacao, Uniao, Unidade,
                         UsuarioSoc, Vinculo, CoberturaRisco, CampoInstitucional, PresencaPlanilha,
                         PrevisaoTreinamento, UnidadeClassificada, Instituicao, Aviso, TreinamentoClinica)
from core.unidades import nome_busca

PRIMEIROS = ["Ana", "Bruno", "Carla", "Diego", "Elisa", "Fábio", "Gabriela", "Heitor", "Isabela", "João", "Karina",
             "Lucas", "Marina", "Nelson", "Olívia", "Paulo", "Rafaela", "Sérgio", "Tatiana", "Vitor", "Yara", "Caio",
             "Débora", "Eduardo", "Fernanda", "Gustavo", "Helena", "Igor", "Juliana", "Leandro"]
SOBRENOMES = ["Almeida", "Barros", "Campos", "Duarte", "Esteves", "Fontes", "Guedes", "Holanda", "Ibarra", "Junqueira",
              "Lacerda", "Moraes", "Nogueira", "Oliveira", "Pacheco", "Queiroz", "Rangel", "Sampaio", "Teixeira",
              "Uchoa", "Vasconcelos", "Xavier", "Zanetti"]
CARGOS = ["Enfermeiro(a)", "Técnico(a) de enfermagem", "Auxiliar administrativo", "Analista de RH", "Professor(a)",
          "Recepcionista", "Auxiliar de serviços gerais", "Coordenador(a)", "Médico(a)", "Técnico(a) de laboratório"]
SETORES = ["Administrativo", "Assistencial", "Pedagógico", "Manutenção", "Recursos Humanos", "Limpeza"]
EXAMES = [("100", "Exame clínico"), ("101", "Audiometria"), ("102", "Hemograma completo"), ("103", "Acuidade visual"),
          ("104", "Eletrocardiograma"), ("105", "Glicemia de jejum")]
EPIS = [("E1", "Luva de procedimento"), ("E2", "Máscara PFF2"), ("E3", "Óculos de proteção"), ("E4", "Protetor auricular"),
        ("E5", "Avental impermeável"), ("E6", "Calçado de segurança")]
VACINAS = ["Hepatite B", "Influenza", "Dupla adulto (dT)", "Tríplice viral"]
MEDICAMENTOS = [("M1", "Dipirona 500 mg"), ("M2", "Soro fisiológico 0,9%"), ("M3", "Paracetamol 750 mg")]
TREINAMENTOS_DEMO = [("Cadastro e carga inicial", "carga"), ("Questionários digitais", "questionario"),
                     ("Exames e convocação", "exames"), ("Controle de EPI", "epi")]

# código, nome, tipo, união, UF, nível de uso (0 a 1: quanto mais alto, mais recente e frequente a movimentação)
EMPRESAS = [
    ("1001", "Hospital Vida Plena", "hospital", "União Norte Exemplo", "PR", 0.95),
    ("1002", "Hospital Santa Aurora", "hospital", "União Norte Exemplo", "SC", 0.55),
    ("1003", "Associação Alfa", "sede", "União Norte Exemplo", "PR", 0.8),
    ("1004", "Associação Beta", "sede", "União Sul Exemplo", "RS", 0.3),
    ("1005", "Rede de Colégios Horizonte", "sede", "União Sul Exemplo", "RS", 0.65),
    ("1006", "Instituto Mirante", "sede", "União Sul Exemplo", "SC", 0.05),
]
NOMES_UNIDADE = ["Unidade Centro", "Unidade Norte", "Unidade Sul", "Unidade Leste"]
CIDADES = {"PR": "Cidade Exemplo", "SC": "Vila Modelo", "RS": "Porto Demonstração"}


class Command(BaseCommand):
    help = "Cria dados fictícios de demonstração (empresas, unidades, funcionários e movimentação)."

    def add_arguments(self, parser):
        parser.add_argument("--limpar", action="store_true", help="Apaga os dados de demonstração antes de criar.")

    def handle(self, *args, **opcoes):
        if Empresa.objects.exists():
            if not opcoes["limpar"]:
                raise CommandError("Já existem empresas no banco. Use --limpar para recriar a demonstração.")
            self._limpar()
        self.rng = random.Random(2026)
        self.agora = timezone.now()
        self.hoje = timezone.localdate()
        self._contador = 0
        self.niveis = {e[0]: e[5] for e in EMPRESAS}
        self.modulo_funcionarios, _ = Modulo.objects.get_or_create(
            codigo=demonstracao.CODIGO_FUNCIONARIOS, defaults={"nome": "Funcionários (demonstração)", "chave": "demonstracao"})
        self._criar_usuarios()
        for codigo, nome, tipo, uniao, uf, nivel in EMPRESAS:
            self._criar_empresa(codigo, nome, tipo, uniao, uf, nivel)
        self._criar_treinamentos()
        demonstracao.complementar(self)
        self.stdout.write(self.style.SUCCESS(
            "Pronto. Entre com o usuário demo e a senha demo12345 (só para demonstração)."))

    # ------------------------------------------------------------------ utilidades
    def _limpar(self):
        modelos = [AcompanhamentoQuestionario, AjusteConvocacao, AtendimentoInCompany, Aso, Atestado, AtestadoRecebido,
                   ChamadoSuporte, Compromisso, ContagemEmpresa, ContagemVida, ContatoUnidade, ConvocacaoExame,
                   CorrespondenciaInstituicao, Documento, DoseVacina, EntregaEpi, EnvioConvocacao, EtapaAcompanhamento,
                   ExameDaFicha, Ficha, Foto, Vinculo, Pessoa, Funcao, LancamentoEstoque, Ocorrencia, PassoFrente,
                   PresencaTreinamento, Prestador, Questionario, RegistroAcompanhamento, RegistroTreinamento,
                   TreinamentoImplantacao, UsuarioSoc, Unidade, Empresa, Uniao,
                   CoberturaRisco, CampoInstitucional, PresencaPlanilha, PrevisaoTreinamento, UnidadeClassificada,
                   Instituicao, Aviso, TreinamentoClinica]
        for modelo in modelos:
            modelo.objects.all().delete()
        Modulo.objects.filter(codigo=demonstracao.CODIGO_FUNCIONARIOS, chave="demonstracao").delete()
        User.objects.filter(username__in=("demo", "cliente")).delete()

    def _n(self):
        self._contador += 1
        return str(self._contador)

    def _data_recente(self, nivel, minimo=0):
        """Uma data no passado. Nível alto = perto de hoje; baixo = meses atrás (vira ocioso)."""
        maximo = int(15 + (1 - nivel) * 330)
        return self.hoje - timedelta(days=self.rng.randint(minimo, max(maximo, minimo + 1)))

    def _base(self, empresa):
        return {"empresa_codigo": empresa, "primeira_vez_visto": self.agora, "atualizado_em": self.agora}

    def _nome_pessoa(self):
        return f"{self.rng.choice(PRIMEIROS)} {self.rng.choice(SOBRENOMES)} {self.rng.choice(SOBRENOMES)}"

    # ------------------------------------------------------------------ usuários
    def _criar_usuarios(self):
        demo = User.objects.create_superuser("demo", "demo@exemplo.org", "demo12345", first_name="Demo")
        PerfilAcesso.objects.create(usuario=demo, todas_empresas=True)
        self.demo = demo
        self.cliente = User.objects.create_user("cliente", "cliente@exemplo.org", "cliente12345", first_name="Cliente")

    # ------------------------------------------------------------------ empresas
    def _criar_empresa(self, codigo, nome, tipo, nome_uniao, uf, nivel):
        uniao, _ = Uniao.objects.get_or_create(nome=nome_uniao, defaults={"nome_busca": nome_busca(nome_uniao)})
        empresa = Empresa.objects.create(codigo=codigo, nome=nome, razao_social=f"{nome} Ltda",
                                         cnpj=f"11.111.{codigo[-3:]}/0001-{int(codigo) % 90 + 10}", uf=uf, tipo=tipo,
                                         uniao=uniao)
        hospital = tipo == "hospital"
        unidades = []
        for i, base in enumerate(NOMES_UNIDADE[: 4 if hospital else 3], start=1):
            nome_unidade = f"{nome} - {base}"
            unidades.append(Unidade.objects.create(
                empresa_codigo=codigo, codigo=f"{codigo}{i:02d}", nome=nome_unidade, nome_busca=nome_busca(nome_unidade),
                cnpj=f"11.111.{codigo[-3:]}/{i:04d}-{(int(codigo) + i) % 90 + 10}", cidade=CIDADES[uf], uf=uf, uniao=uniao))
        if empresa.codigo == "1001":
            PerfilAcesso.objects.create(usuario=self.cliente).empresas.add(empresa)

        funcionarios = []  # (código, nome, unidade, cargo, setor)
        for unidade in unidades:
            for _ in range(self.rng.randint(6, 11)):
                funcionarios.append((f"{codigo}{len(funcionarios) + 1:03d}", self._nome_pessoa(), unidade,
                                     self.rng.choice(CARGOS), self.rng.choice(SETORES)))

        self._movimentar(empresa, unidades, funcionarios, nivel, hospital)
        self.stdout.write(f"  {nome}: {len(unidades)} unidades, {len(funcionarios)} funcionários")

    def _movimentar(self, empresa, unidades, funcionarios, nivel, hospital):
        cod = empresa.codigo
        b = self._base(cod)
        fichas, exames, asos, atestados, epis, convocacoes, vidas, presencas, cadastro = [], [], [], [], [], [], [], [], []
        for codigo_f, nome_f, unidade, cargo, setor in funcionarios:
            # Algumas unidades da mesma empresa ficam mais paradas que outras.
            nivel_u = max(0.0, min(1.0, nivel + self.rng.uniform(-0.25, 0.25)))
            situacao = self.rng.choices(["Ativo", "Férias", "Afastado", "Pendente", "Inativo"], [82, 6, 5, 3, 4])[0]
            admissao = self.hoje - timedelta(days=self.rng.randint(15, 280) if self.rng.random() < 0.18 else self.rng.randint(300, 3500))
            nascimento = date(self.rng.randint(1965, 2002), self.rng.randint(1, 12), self.rng.randint(1, 28))
            alteracao = self.hoje - timedelta(days=self.rng.randint(5, 300))
            cadastro.append(demonstracao.foto_funcionario(self.modulo_funcionarios, self.agora, cod, unidade, codigo_f, nome_f,
                                                          setor, cargo, situacao, admissao, nascimento, alteracao))
            dia_clinico = None
            if self.rng.random() < nivel_u * 0.7 + 0.05:
                dia = self._data_recente(nivel_u)
                dia_clinico = dia
                seq = self._n()
                fichas.append(Ficha(**b, sequencia_ficha=seq, funcionario_codigo=codigo_f, data_ficha=dia,
                                    tipo_ficha=self.rng.choice(["1", "2", "2", "2", "3"])))
                exames.append(ExameDaFicha(**b, sequencia_resultado=self._n(), sequencia_ficha=seq, data_ficha=dia,
                                           data_exame=dia, codigo_exame="CLINICO", nome_exame="Exame clínico"))
                for cod_exame, nome_exame in self.rng.sample(EXAMES[1:], 1):
                    exames.append(ExameDaFicha(**b, sequencia_resultado=self._n(), sequencia_ficha=seq, data_ficha=dia,
                                               data_exame=dia, codigo_exame=cod_exame, nome_exame=nome_exame))
                asos.append(Aso(**b, funcionario_codigo=codigo_f, data_aso=dia, tipo_aso="Periódico",
                                parecer="Apto", validade="12 meses", data_ficha=dia))
            if self.rng.random() < nivel_u * 0.5:
                inicio = self._data_recente(nivel_u)
                dias = self.rng.randint(1, 5)
                atestados.append(Atestado(**b, codigo_atestado=self._n(), funcionario_codigo=codigo_f,
                                          unidade_nome=unidade.nome, setor_nome=setor, cargo_nome=cargo,
                                          tipo_atestado="1", data_ficha=inicio, data_inicio=inicio,
                                          data_fim=inicio + timedelta(days=dias), dias_afastados=dias,
                                          data_criacao=inicio))
            if self.rng.random() < nivel_u * 0.8:
                for codigo_epi, nome_epi in self.rng.sample(EPIS, 2):
                    entrega = self._data_recente(nivel_u)
                    epis.append(EntregaEpi(**b, codigo_entrega=self._n(), data_entrega=entrega, codigo_epi=codigo_epi,
                                           nome_epi=nome_epi, quantidade=self.rng.randint(1, 4),
                                           data_troca=entrega + timedelta(days=180), funcionario_nome=nome_f,
                                           funcionario_codigo=codigo_f, matricula=codigo_f, unidade_codigo=unidade.codigo,
                                           setor_nome=setor, cargo_nome=cargo))
            if situacao != "Inativo":
                base_conv = dict(empresa_codigo=cod, funcionario_codigo=codigo_f, nome_funcionario=nome_f,
                                 situacao_funcionario=situacao.upper(), unidade_nome=unidade.nome, unidade_codigo=unidade.codigo,
                                 cnpj_unidade=unidade.cnpj, setor=setor, cargo=cargo, data_admissao=admissao, periodicidade=12,
                                 origem="Risco ocupacional (exemplo)", visto_ate=self.agora)
                if dia_clinico:
                    # O exame venceu, foi feito (versão fechada, conta como realizado) e a próxima data já está marcada
                    fechada = min(self.agora, timezone.make_aware(datetime.combine(dia_clinico + timedelta(days=1), time(9))))
                    convocacoes.append(ConvocacaoExame(**base_conv, codigo_exame="CLINICO", nome_exame="Exame clínico",
                                                       ultimo_pedido=dia_clinico - timedelta(days=365), refazer=dia_clinico,
                                                       visto_desde=self.agora - timedelta(days=420), substituido_em=fechada))
                    convocacoes.append(ConvocacaoExame(**base_conv, codigo_exame="CLINICO", nome_exame="Exame clínico",
                                                       ultimo_pedido=dia_clinico, data_resultado=dia_clinico,
                                                       refazer=dia_clinico + timedelta(days=365), visto_desde=fechada))
                else:
                    sorteio = self.rng.random()
                    refazer = (self.hoje + timedelta(days=self.rng.randint(1, 6)) if sorteio < 0.07 else
                               self.hoje - timedelta(days=self.rng.randint(1, 120)) if sorteio < 0.32 else
                               self.hoje + timedelta(days=self.rng.randint(7, 170)))
                    convocacoes.append(ConvocacaoExame(**base_conv, codigo_exame="CLINICO", nome_exame="Exame clínico",
                                                       ultimo_pedido=refazer - timedelta(days=365), refazer=refazer,
                                                       visto_desde=self.agora - timedelta(days=60)))
                for cod_exame, nome_exame in self.rng.sample(EXAMES[1:], 1):
                    refazer = self.hoje + timedelta(days=self.rng.randint(-60, 150))
                    convocacoes.append(ConvocacaoExame(**base_conv, codigo_exame=cod_exame, nome_exame=nome_exame,
                                                       ultimo_pedido=refazer - timedelta(days=365), refazer=refazer,
                                                       visto_desde=self.agora - timedelta(days=60)))
                if self.rng.random() < nivel_u * 0.6:
                    data_lista = self._data_recente(nivel_u)
                    presencas.append(PresencaTreinamento(**b, funcionario_codigo=codigo_f, nome_turma="Turma Integração",
                                                         data_lista=data_lista, unidade_nome=unidade.nome, setor_nome=setor,
                                                         cargo_nome=cargo, chamadas=1, presencas=1))
                for k in range(1, 4):  # contagem de vidas dos últimos 3 meses
                    mes = (self.hoje.replace(day=1) - timedelta(days=30 * (k - 1))).replace(day=1)
                    vidas.append(ContagemVida(empresa_codigo=cod, mes=mes, funcionario_codigo=codigo_f, nome=nome_f,
                                              unidade_codigo=unidade.codigo, unidade_nome=unidade.nome, situacao="ATIVO",
                                              data_admissao=admissao))
        Foto.objects.bulk_create(cadastro, batch_size=500)
        for modelo, lote in ((Ficha, fichas), (ExameDaFicha, exames), (Aso, asos), (Atestado, atestados),
                             (EntregaEpi, epis), (ConvocacaoExame, convocacoes), (PresencaTreinamento, presencas),
                             (ContagemVida, vidas)):
            modelo.objects.bulk_create(lote, batch_size=500)

        for k in range(1, 4):
            mes = (self.hoje.replace(day=1) - timedelta(days=30 * (k - 1))).replace(day=1)
            ContagemEmpresa.objects.create(empresa_codigo=cod, mes=mes, nome=empresa.nome, cnpj=empresa.cnpj,
                                           numero_vidas=len(funcionarios))

        self._documentos_agenda_ocorrencias(cod, b, unidades, funcionarios, nivel)
        self._questionarios(cod, nivel)
        if hospital:
            self._vacinas_e_estoque(cod, b, unidades, funcionarios, nivel)

    def _documentos_agenda_ocorrencias(self, cod, b, unidades, funcionarios, nivel):
        documentos, compromissos, ocorrencias = [], [], []
        for unidade in unidades:
            nivel_u = max(0.0, min(1.0, nivel + self.rng.uniform(-0.25, 0.25)))
            for tipo, nome in (("4", "PCMSO"), ("14", "PGR"), ("5", "LTCAT")):
                if self.rng.random() < nivel_u + 0.2:
                    emissao = self._data_recente(nivel_u, 5)
                    documentos.append(Documento(**b, codigo_arquivo=self._n(), codigo_ged=tipo,
                                                nome_ged=f"{nome} - {unidade.nome}", tipo_ged=tipo,
                                                unidade_codigo=unidade.codigo, data_upload=emissao,
                                                data_emissao=emissao, data_validade=emissao + timedelta(days=365)))
            for _ in range(self.rng.randint(0, int(1 + nivel_u * 8))):
                dia = self._data_recente(nivel_u)
                compromissos.append(Compromisso(**b, codigo_agendamento=self._n(),
                                                funcionario_codigo=self.rng.choice(funcionarios)[0],
                                                unidade_nome=unidade.nome, tipo_compromisso="1",
                                                nome_tipo_compromisso="Exame ocupacional", data_compromisso=dia,
                                                hora_inicio="08:00", hora_chegada="08:05", hora_saida="08:40",
                                                situacao="Realizado", data_inclusao=dia - timedelta(days=3)))
            for _ in range(self.rng.randint(0, 2) if nivel_u > 0.3 else 0):
                dia = self._data_recente(nivel_u)
                ocorrencias.append(Ocorrencia(**b, codigo_ocorrencia=self._n(), tipo_registro="Acidente sem afastamento",
                                              data_ocorrencia=dia, unidade_codigo=unidade.codigo, setor_codigo="1",
                                              dias_perdidos=0, dias_debitados=0))
        for modelo, lote in ((Documento, documentos), (Compromisso, compromissos), (Ocorrencia, ocorrencias)):
            modelo.objects.bulk_create(lote, batch_size=500)

    def _questionarios(self, cod, nivel):
        for i, nome in enumerate(("Riscos psicossociais 2026", "Clima e saúde 2026"), start=1):
            if self.rng.random() > nivel + 0.2:
                continue
            gerados = self.rng.randint(40, 120)
            respondidos = int(gerados * self.rng.uniform(0.3, 0.95))
            inicio = self._data_recente(nivel, 10)
            Questionario.objects.create(
                empresa_codigo=cod, codigo=f"{cod}{i}", nome=nome, modelo="Modelo padrão", anonimo=True,
                data_inicio=inicio, data_fim=inicio + timedelta(days=45), todos_funcionarios=True,
                links_gerados=gerados, links_respondidos=respondidos, links_pendentes=gerados - respondidos,
                detalhado_em=self.agora, primeira_vez_visto=self.agora, atualizado_em=self.agora)

    def _vacinas_e_estoque(self, cod, b, unidades, funcionarios, nivel):
        doses, lancamentos, recebidos = [], [], []
        for codigo_f, _, unidade, cargo, setor in funcionarios:
            if self.rng.random() < nivel:
                doses.append(DoseVacina(
                    empresa_codigo=cod, funcionario_hash=f"demo{codigo_f}", vacina=self.rng.choice(VACINAS),
                    campanha="Campanha 2026", dose=1, data_aplicacao=self._data_recente(nivel),
                    unidade_nome=unidade.nome, setor_nome=setor, cargo_nome=cargo,
                    primeira_vez_visto=self.agora, atualizado_em=self.agora))
            if self.rng.random() < nivel * 0.3:
                envio = self._data_recente(nivel)
                recebidos.append(AtestadoRecebido(
                    empresa_codigo=cod, funcionario_hash=f"demo{codigo_f}", data_envio=envio, unidade_nome=unidade.nome,
                    setor_nome=setor, cargo_nome=cargo, status=self.rng.choice(["Aprovado", "Aguardando análise"]),
                    analisado=True, data_ultima_movimentacao=envio, primeira_vez_visto=self.agora,
                    atualizado_em=self.agora))
        for unidade in unidades:
            for codigo_item, nome_item in MEDICAMENTOS:
                for _ in range(self.rng.randint(1, 4)):
                    qtd = self.rng.randint(5, 60)
                    lancamentos.append(LancamentoEstoque(
                        empresa_codigo=cod, tipo_item="MEDICAMENTO", unidade_codigo=unidade.codigo,
                        unidade_nome=unidade.nome, item_codigo=codigo_item, item_nome=nome_item, unidade_medida="UN",
                        data=self._data_recente(nivel), movimento=self.rng.choice(["ENTRADA", "SAIDA"]),
                        quantidade=qtd, valor_unitario=2, valor_total=qtd * 2, gravado_em=self.agora))
        for modelo, lote in ((DoseVacina, doses), (LancamentoEstoque, lancamentos), (AtestadoRecebido, recebidos)):
            modelo.objects.bulk_create(lote, batch_size=500)

    # ------------------------------------------------------------------ treinamentos e prestadores
    def _criar_treinamentos(self):
        for posicao, (nome, modulo) in enumerate(TREINAMENTOS_DEMO, start=1):
            t, _ = Treinamento.objects.get_or_create(nome=nome, defaults={"modulo": modulo, "ordem": posicao * 10})
            for k in range(3):
                RegistroTreinamento.objects.create(
                    treinamento=t, empresa_codigo=EMPRESAS[k][0], unidade_codigo=f"{EMPRESAS[k][0]}01",
                    data=self.hoje - timedelta(days=self.rng.randint(5, 120)), instrutor="Instrutor(a) Exemplo",
                    participantes=["Participante A", "Participante B"], criado_por=User.objects.get(username="demo"))
        for codigo, nome, cidade, uf in (("900", "Clínica Saúde Ocupacional Exemplo", "Cidade Exemplo", "PR"),
                                         ("901", "Laboratório Modelo", "Vila Modelo", "SC")):
            Prestador.objects.get_or_create(codigo=codigo, defaults={"nome": nome, "razao_social": f"{nome} Ltda",
                                                                      "cidade": cidade, "uf": uf})
