"""
Dados FICTÍCIOS das telas mais novas: riscos por unidade, relatório de presença, agenda de treinamentos, instituições
acompanhadas, avisos e treinamento de clínicas. Chamado por `demonstracao.complementar`. Nada vem de um cliente real.
"""
import hashlib
from collections import defaultdict
from datetime import datetime, time, timedelta

from django.contrib.auth.models import User
from django.utils import timezone

from core.models import (Aviso, CampoInstitucional, CoberturaRisco, Foto, Instituicao, PresencaPlanilha, PrevisaoTreinamento,
                         Treinamento, TreinamentoClinica, Uniao, Unidade, UnidadeClassificada)
from core.unidades import nome_busca

AREAS = ["SUX", "SST", "AMX", "GPX"]
INSTRUTORES = ["Analista de Suporte A", "Analista de Suporte B", "Analista de Suporte C"]
PRESENCA_TREINAMENTOS = ["Cadastro e carga inicial", "Questionários digitais", "Exames e convocação", "Controle de EPI"]


def complementar(cmd, unidades, empresas, por_empresa):
    rng, hoje, agora, demo = cmd.rng, cmd.hoje, cmd.agora, cmd.demo
    _riscos(rng, agora, unidades)
    _presenca(rng, hoje, agora, empresas, por_empresa)
    _agenda(rng, hoje, agora, unidades, demo)
    _instituicoes(unidades, empresas, demo)
    _avisos(agora, demo)
    _clinicas(rng, hoje, demo)
    cmd.stdout.write("  Riscos, presença, agenda, instituições, avisos e clínicas criados")


def _riscos(rng, agora, unidades):
    cargos = defaultdict(set)
    for f in Foto.objects.filter(modulo__codigo="193228"):
        d = f.dados
        cargos[(f.empresa_codigo, d.get("CODIGOUNIDADE"))].add((d["NOMESETOR"], d["CODIGOSETOR"], d["NOMECARGO"], d["CODIGOCARGO"]))
    for i, u in enumerate(unidades):
        lista = sorted(cargos.get((u.empresa_codigo, u.codigo), ()))
        if not lista:
            continue
        # empresas com nível de uso baixo têm mais cargos sem risco
        faltam = 0 if i % 5 == 0 else rng.randint(1, max(1, len(lista) // 3 + 1))
        sem = lista[:faltam]
        usa_ghe = u.empresa_codigo in ("1001", "1003", "1005")
        CoberturaRisco.objects.create(
            empresa_codigo=u.empresa_codigo, unidade_codigo=u.codigo, unidade_nome=u.nome, usa_ghe=usa_ghe,
            cargos_ativos=len(lista), cargos_com_risco=len(lista) - len(sem),
            ghes_ativos=rng.randint(3, 12) if usa_ghe else 0,
            sem_risco=[{"setor": s, "setor_codigo": sc, "cargo": c, "cargo_codigo": cc} for s, sc, c, cc in sem],
            lido_em=agora - timedelta(hours=rng.randint(1, 20)))


def _presenca(rng, hoje, agora, empresas, por_empresa):
    unioes = {u.nome: u for u in Uniao.objects.all()}
    siglas = {"1001": "ALFA", "1002": "ALFA", "1003": "ALFA", "1004": "BETA", "1005": "BETA", "1006": "GAMA"}
    for sigla, nome, uniao in (("ALFA", "Associação Alfa", "União Norte Exemplo"), ("BETA", "Associação Beta", "União Sul Exemplo"),
                               ("GAMA", "Instituto Mirante", "União Sul Exemplo")):
        CampoInstitucional.objects.get_or_create(sigla=sigla, defaults={"nome": nome, "uniao": unioes.get(uniao),
                                                                         "emails": "relatorios@exemplo.org"})
    n = 0
    for empresa, unidades in por_empresa.items():
        nivel = {"1001": 0.9, "1002": 0.6, "1003": 0.75, "1004": 0.35, "1005": 0.55, "1006": 0.05}.get(empresa, 0.5)
        funcionarios = [(f.dados["NOME"], f.dados["CODIGOUNIDADE"])
                        for f in Foto.objects.filter(modulo__codigo="193228", empresa_codigo=empresa)]
        for u in unidades:
            doDa = [nome for nome, cod in funcionarios if cod == u.codigo]
            for nome in doDa:
                if rng.random() > nivel * 0.8:
                    continue
                for trein in rng.sample(PRESENCA_TREINAMENTOS, rng.randint(1, 3)):
                    dia = hoje - timedelta(days=rng.randint(3, 330))
                    n += 1
                    cpf = f"{rng.randint(100, 999)}.{rng.randint(100, 999)}.{rng.randint(100, 999)}-{rng.randint(10, 99)}"
                    PresencaPlanilha.objects.create(
                        chave=hashlib.sha1(f"{nome}{dia}{trein}{n}".encode()).hexdigest()[:40], linha=n + 1, data=dia, nome=nome,
                        cpf=cpf, campo=siglas.get(empresa, "ALFA"), unidade=u.nome, profissional=rng.choice(INSTRUTORES),
                        treinamento=trein, area=rng.choice(AREAS), tipo_unidade="Hospital" if empresa in ("1001", "1002") else "Sede",
                        primeira_leitura=agora, lida_em=agora)


def _agenda(rng, hoje, agora, unidades, demo):
    treinos = list(Treinamento.objects.order_by("ordem"))
    if not treinos:
        return
    for i, u in enumerate(unidades):
        if u.empresa_codigo == "1006":
            continue
        t = treinos[i % len(treinos)]
        # atrasada, próxima semana, mês seguinte; metade confirmada pela unidade
        dias = (-(6 + i % 9), 3 + i % 10, 20 + i % 25)[i % 3]
        data = hoje + timedelta(days=dias)
        confirmada = i % 2 == 0 and dias > 0
        PrevisaoTreinamento.objects.create(
            empresa_codigo=u.empresa_codigo, unidade_codigo=u.codigo, treinamento=t, data=data, ano=data.year,
            instrutor=INSTRUTORES[i % len(INSTRUTORES)], horario=time(9 + i % 6, 0) if i % 2 == 0 else None,
            confirmada_em=agora if confirmada else None, confirmada_por=demo if confirmada else None, criado_por=demo)


def _instituicoes(unidades, empresas, demo):
    for empresa in empresas.values():
        uniao = empresa.uniao.nome if empresa.uniao else ""
        inst, _ = Instituicao.objects.get_or_create(
            chave=f"{nome_busca(uniao)}|{nome_busca(empresa.nome)}",
            defaults={"nome": empresa.nome, "associacao": "ALFA" if "Alfa" in empresa.nome else "", "acompanhar": empresa.codigo != "1006"})
        for u in Unidade.objects.filter(empresa_codigo=empresa.codigo):
            UnidadeClassificada.objects.get_or_create(empresa_codigo=u.empresa_codigo, unidade_codigo=u.codigo,
                                                      defaults={"instituicao": inst, "por": demo})


def _avisos(agora, demo):
    Aviso.objects.create(titulo="Novidade: tela de riscos por unidade", texto="Veja quais cargos ainda estão sem risco cadastrado.",
                         publico=Aviso.EQUIPE, criado_por=demo)
    Aviso.objects.create(titulo="Treinamentos da semana", texto="Confira a agenda de treinamentos das unidades (exemplo).",
                         publico=Aviso.TODOS, criado_por=demo)


def _clinicas(rng, hoje, demo):
    for i, (codigo, nome) in enumerate((("900", "Clínica Saúde Ocupacional Exemplo"), ("901", "Laboratório Modelo"))):
        for k in range(2):
            TreinamentoClinica.objects.create(
                clinica_codigo=codigo, clinica_nome=nome, assunto="Utilização do sistema SOC",
                data=hoje - timedelta(days=15 + 30 * k + i * 7), horario=time(14, 0), instrutor=INSTRUTORES[(i + k) % 3],
                participantes=["Participante A", "Participante B"], criado_por=demo)
