from __future__ import annotations
import re
from collections import Counter
from datetime import date

import marco
import validators as v

_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class DataInvalida(ValueError):
    pass


def escolher_data(datas: list[str], pedida: str | None) -> str | None:
    """Data pedida (se estiver na janela da fonte); senão hoje, se houver; senão a primeira disponível (D+1)."""
    if pedida:
        if not _ISO.match(pedida):
            raise DataInvalida("Data inválida: use AAAA-MM-DD.")
        if pedida not in datas:
            raise DataInvalida(f"Sem dados para {pedida}. Datas disponíveis: {', '.join(datas) or 'nenhuma'}.")
        return pedida
    hoje = date.today().isoformat()
    return hoje if hoje in datas else (datas[0] if datas else None)


def rodar(fonte, data: str | None = None):
    """Executa a auditoria completa. Retorna (registros, ocorrencias, data_usada, datas_disponiveis)."""
    datas = fonte.datas()
    usada = escolher_data(datas, data)
    if usada is None:                       # nenhum relatório na janela D+1..D+5
        return [], [], None, datas
    regs = v.normalizar(fonte.carregar(usada))        # serviços NÃO SE APLICA já saem aqui
    ocorrencias = v.analisar(regs)
    v.classificar_servicos(regs, ocorrencias)
    return regs, ocorrencias, usada, datas


def resumo(regs, ocorrencias, extras) -> dict:
    sit = Counter(r["situacao"] for r in regs)
    return {
        "total_servicos": len(regs),
        "com_ocorrencia": sum(1 for r in regs if r["severidade"]),
        "inconsistencia": sit["INCONSISTÊNCIA"],
        "checagem": sit["CHECAGEM NECESSÁRIA"],
        "dados": sit["DADOS PENDENTES"],
        "corretos": sit["CORRETO"],
        "juncao_ok": sum(1 for r in regs if r["juncao"] == "ok"),
        "juncao_ambigua": sum(1 for r in regs if r["juncao"] == "ambigua"),
        "sem_correspondencia": sum(1 for r in regs if r["juncao"] == "sem_correspondencia"),
        **extras,
    }


def montar_resposta(fonte, data: str | None = None, gravar_marco: bool = True) -> dict:
    regs, ocorrencias, usada, datas = rodar(fonte, data)
    cards = v.agrupar_por_card(ocorrencias)
    vazio = usada is None
    return {
        "data": usada,
        "datas": datas,
        "hoje": date.today().isoformat(),
        "avisos": list(getattr(fonte, "avisos", [])),
        "mensagem": fonte.mensagem_vazio() if vazio and hasattr(fonte, "mensagem_vazio") else None,
        "janela_extra_min": v.JANELA_EXTRA_MIN,
        "plataformas_validas": [min(v.PLATAFORMAS_VALIDAS), max(v.PLATAFORMAS_VALIDAS)],
        "resumo": resumo(regs, ocorrencias, {"sigla_sem_venda": 0} if vazio else fonte.extras(usada)),
        "contagem": {k: len(i) for k, i in cards.items()},
        "cards": cards,
        "ocorrencias": ocorrencias,
        "servicos": regs,
        "marco": (marco.resumo_vazio() if vazio
                  else marco.atualizar(ocorrencias, usada or "", gravar=gravar_marco, servicos=regs)),
    }
