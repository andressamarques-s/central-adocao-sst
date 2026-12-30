"""
Gravação das "fotos" dos Exporta Dados que só mostram o estado atual.

Cada registro recebido vira uma versão na tabela Foto. Se na rodada seguinte
ele vier igual, só o `visto_ate` avança; se vier diferente, a versão antiga é
fechada e nasce outra; se não vier mais, a versão é fechada (removido). Assim
o histórico cresce só quando algo muda, e dá para saber o estado em qualquer data.

Só os `campos` usados pelas telas decidem se mudou. O registro inteiro (CPF, contatos...) fica em
`dados_soc`, para consulta: quando só ele muda, a versão atual é atualizada, sem criar outra.
"""
import hashlib
import json

from django.db import transaction

from .models import Foto

TAMANHO_LOTE = 500


def calcular_hash(dados):
    return hashlib.sha256(json.dumps(dados, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def filtrar_campos(registro, campos):
    """Os campos que as telas usam e que decidem quando nasce uma versão nova."""
    return {campo: registro.get(campo) for campo in campos}


def registro_completo(registro):
    """O registro como veio do SOC, sem os campos internos (que começam com "_")."""
    return {k: v for k, v in registro.items() if not str(k).startswith("_")}


def gravar_foto(modulo, empresa_codigo, registros, chave_de, campos, agora, escopo="", remover_ausentes=True):
    """
    Grava os `registros` de uma consulta (módulo + empresa + escopo).

    remover_ausentes=False quando a consulta foi parcial (ex.: uma das janelas
    de data falhou) - aí quem não veio não é marcado como removido.

    Devolve (novos, alterados, removidos).
    """
    recebidos = {}
    for registro in registros:
        recebidos[chave_de(registro)] = (filtrar_campos(registro, campos), registro_completo(registro))

    novos = alterados = removidos = 0

    with transaction.atomic():
        atuais = {
            foto.chave: foto
            for foto in Foto.objects.filter(
                modulo=modulo, empresa_codigo=empresa_codigo, escopo=escopo, substituido_em__isnull=True
            )
        }

        criar = []
        fechar = []
        manter_ids = []
        completar = []  # mesma versão, mas o registro completo mudou (ex.: telefone)

        for chave, (dados, completo) in recebidos.items():
            hash_dados = calcular_hash(dados)
            atual = atuais.pop(chave, None)

            if atual and atual.hash == hash_dados:
                manter_ids.append(atual.id)
                if atual.dados_soc != completo:
                    atual.dados_soc = completo
                    completar.append(atual)
                continue

            if atual:
                atual.substituido_em = agora
                fechar.append(atual)
                alterados += 1
            else:
                novos += 1

            criar.append(Foto(
                modulo=modulo, empresa_codigo=empresa_codigo, escopo=escopo, chave=chave,
                dados=dados, dados_soc=completo, hash=hash_dados, visto_desde=agora, visto_ate=agora,
            ))

        if remover_ausentes:
            for foto in atuais.values():
                foto.substituido_em = agora
                fechar.append(foto)
                removidos += 1

        for inicio in range(0, len(manter_ids), TAMANHO_LOTE):
            Foto.objects.filter(id__in=manter_ids[inicio:inicio + TAMANHO_LOTE]).update(visto_ate=agora)
        Foto.objects.bulk_update(fechar, ["substituido_em"], batch_size=TAMANHO_LOTE)
        Foto.objects.bulk_update(completar, ["dados_soc"], batch_size=TAMANHO_LOTE)
        Foto.objects.bulk_create(criar, batch_size=TAMANHO_LOTE)

    return novos, alterados, removidos
