from __future__ import annotations
import unicodedata
from datetime import date, datetime, time
import pandas as pd
import classes as cl
import re
from locais import nome_local, eh_vitoria

PLATAFORMAS_VALIDAS = range(20, 31)   
PLATAFORMAS_SAZONAIS = {20, 28, 29, 30}   
JANELA_EXTRA_MIN = 20                 
                                      
DIA = 1440

CARDS = {
    "capacidade": {"CAP_NEG", "CLASSE_INF"},
    "classe": {"CAP_POS", "CLASSE_SEM_MATRIZ", "CLASSE_CHECAGEM"},
    "plataforma": {"PLAT_AUSENTE", "PLAT_INVALIDA", "PLAT_REPETIDA", "EXTRA_JANELA"},
    # ocorrências de dados continuam acessíveis na interface
    "dados": {"HORARIO_INVALIDO", "JUNCAO_AMBIGUA", "SEM_CORRESPONDENCIA", "DADOS_INSUFICIENTES",
              "CLASSE_DESCONHECIDA", "FROTA_NAO_MAPEADA"},
}

ALIAS = {
    "servico": {"servico"},
    "dupla": {"servico dupla", "servico conjugado"},

    # Fontes distintas: não podem compartilhar a mesma chave no rename.
    "tipo_ttbs": {"tipo"},
    "tipo_servico_sigla": {"tipo servico", "tipo de servico"},

    "linha": {"linha"},
    "linha_excel": {"linha planilha"},
    "data": {"data"},
    "horario": {"horario", "horario do servico"},
    "origem": {"origem"},
    "destino": {"destino"},

    "cap_ttbs": {"capacidade ttbs", "cap ttbs"},

    "juncao": {"juncao"},
    "classe": {"classe (ttbs)", "classe ttbs", "classe", "classe do veiculo escalado", "classe escalada"},
    "frota": {"frota sigla", "frota"},
    "plataforma": {"plataforma"},
    "duracao": {"duracao", "duracao min"},
}


def _norm(s) -> str:
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    return s.strip().lower()


def _vazio(v) -> bool:
    return v is None or (not isinstance(v, str) and pd.isna(v)) or str(v).strip() == ""


def _id(v):
    if _vazio(v):
        return None
    try:
        f = float(v)
        return str(int(f)) if f.is_integer() else str(v).strip()
    except (TypeError, ValueError):
        return str(v).strip()


def para_minutos(v):
    if _vazio(v):
        return None
    if isinstance(v, (datetime, pd.Timestamp, time)):
        return v.hour * 60 + v.minute
    try:
        h, m = [int(x) for x in str(v).strip().split(":")[:2]]
    except ValueError:
        return None
    return h * 60 + m if 0 <= h < 24 and 0 <= m < 60 else None


def para_int(v):
    if _vazio(v):
        return None
    try:
        return int(float(str(v).replace(",", ".")))
    except ValueError:
        return None


def para_data(v):
    """dd/mm/aaaa, aaaa-mm-dd ou data do Excel -> 'aaaa-mm-dd'."""
    if _vazio(v):
        return None
    if isinstance(v, (datetime, pd.Timestamp)):
        return v.strftime("%Y-%m-%d")
    s = str(v).strip()[:10]
    for f in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, f).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return None


def _texto(v):
    return None if _vazio(v) else str(v).strip()


def _chave(coluna):
    n = _norm(coluna)
    for k, al in ALIAS.items():
        if n in al:
            return k
    for k, al in ALIAS.items():
        if any(len(a) > 8 and n.startswith(a) for a in al):
            return k
    return None


def _eh_extra(valor, sigla=False) -> bool:
    """EXTRA = valor exato 'extra' após normalização (caixa/acentos). Na SIGLA o código numérico do cadastro
    ("2 - Extra") é removido antes da comparação; "Extra Fixo", "Reforço" etc. NÃO são EXTRA."""
    if valor is None:
        return False
    n = _norm(valor)
    if sigla:
        n = re.sub(r"^\s*[a-z0-9]\s*-\s*", "", n)
    return n == "extra"


def _tem_evidencia_multi(r) -> bool:
    """Indício de veículo de vários serviços (DD ou DOUBLE): descrição comercial (Totalbus) OU frota (SIGLA)."""
    if any(cl.eh_classe_multi(c) for c in cl.classes_vendidas(r["classe"])):
        return True
    if r["classe"] and _norm(r["classe"]).startswith(("dd", "double")):
        return True
    return bool(r["frota"]) and any(cl.eh_classe_multi(c) for c in cl.classes_da_frota(r["frota"]))


def _num_servico(p) -> str:
    p = str(p).strip()
    return str(int(p)) if p.isdigit() else p          # "0521" -> "521" (igual ao identificador do serviço)


def _membros(r) -> set:
    """Serviços da mesma operação conjugada ("4243/4244/4245" -> {4243, 4244, 4245}), sem espaços e sem zeros à esquerda."""
    return {_num_servico(p) for p in re.split(r"/", r["dupla"] or "") if p.strip()}


def _mesma_conjugacao(a, b) -> bool:
    ma, mb = _membros(a), _membros(b)
    return bool(b["servico"] in ma or a["servico"] in mb or (a["dupla"] and a["dupla"] == b["dupla"]))


def _separados_pela_conjugacao(la, lb) -> bool:
    """A SIGLA informa conjugação para os dois lados e ela NÃO os une: números consecutivos de veículos diferentes."""
    if not any(x["dupla"] for x in la) or not any(x["dupla"] for x in lb):
        return False
    return not any(_mesma_conjugacao(a, b) for a in la for b in lb)


def _nao_se_aplica(r) -> bool:
    """Frota (ou classe) classificada como NÃO SE APLICA: o serviço sai da auditoria por completo."""
    return cl.NAO_SE_APLICA in r["classes_escaladas"] or cl.NAO_SE_APLICA in cl.classes_vendidas(r["classe"])


def _sem_aplicacao(r) -> bool:
    return _nao_se_aplica(r) or r["classe_resultado"] == "N/A"


def _ordem_servico(sv):
    return (0, int(sv)) if str(sv).isdigit() else (1, str(sv))


def _familia_do_veiculo(classes_v):
    fams = {cl.familia_da_classe(c) for c in classes_v}
    return next(iter(fams)) if len(fams) == 1 else None


def _montar_grupo(membros) -> dict:
    """Consolida UM veículo físico vendido como vários serviços comerciais (DD, DOUBLE ou qualquer outra classe)."""
    servs = sorted({m["servico"] for m in membros}, key=_ordem_servico)
    ok = [m for m in membros if m["juncao"] == "ok"]
    assinaturas = {tuple(sorted(m["classes_escaladas"])) for m in ok}
    classes_v = list(next(iter(assinaturas))) if len(assinaturas) == 1 else []        # frotas divergentes = sem veículo
    cap_sigla = capacidade_sigla(classes_v) if classes_v else None
    caps = [m["cap_ttbs"] for m in membros]
    total = sum(caps) if all(c is not None for c in caps) else None
    conj = set().union(*[_membros(m) for m in membros])
    completo = not conj or conj <= set(servs)                          # a SIGLA não cita serviço fora do grupo
    conjugacao = ("ausente" if not conj else "confirmada" if conj == set(servs) and all(m["dupla"] for m in membros)
                  else "parcial")
    aplicavel = bool(classes_v) and not any(_sem_aplicacao(m) for m in membros)
    auditavel = (len(ok) == len(membros) and aplicavel and cap_sigla is not None and total is not None and completo)

    fam_v = _familia_do_veiculo(classes_v)                              # DD, DOUBLE ou None (veículo comum)
    fam_c = {cl.familia_da_descricao(m["classe"]) for m in membros} - {None}   # famílias dos pedaços comerciais
    vendido_como_multi = any(_norm(m["classe"] or "").startswith(("dd", "double")) for m in membros)
    if aplicavel and fam_v and fam_c == {fam_v}:
        modo = "contextual"            # veículo DD/DOUBLE: cada serviço é um pedaço; classe avaliada no grupo
    elif aplicavel and vendido_como_multi and fam_c and fam_c != {fam_v}:
        modo = "grupo_divergente"      # vendido como DD/DOUBLE, escalado em veículo de outra família
    else:
        modo = "indefinido"            # veículo comum / sem veículo conhecido: cada serviço segue a MATRIZ
    return {
        "id": "/".join(servs), "servicos": servs, "familia": fam_v or (next(iter(fam_c)) if len(fam_c) == 1 else None),
        "cap_ttbs_total": total, "cap_sigla": cap_sigla,
        "diferenca": (cap_sigla - total) if auditavel else None, "auditavel": auditavel, "completo": completo,
        "conjugacao": conjugacao, "conjugacao_servicos": sorted(conj, key=lambda x: (len(x), x)),
        "modo": modo, "classes_veiculo": classes_v,
        "partes": [{"servico": m["servico"], "classe": m["classe"], "cap_ttbs": m["cap_ttbs"]} for m in membros],
    }


def _rotulo_grupo(g) -> str:
    return {"DD": "DD", "DOUBLE": "DOUBLE"}.get(g.get("familia"), "conjugado") + " " + "/".join(g["servicos"])


def _elegivel_sem_conjugacao(r) -> bool:
    """Serviço sem conjugação na SIGLA que pode ser pedaço de um veículo DD/DOUBLE: classe comercial DD/DOUBLE/CAMA*/
    LEITO INDIVIDUAL ou frota DD/DOUBLE."""
    return cl.eh_componente_multi(r["classe"]) or _tem_evidencia_multi(r)


def _componentes_conjugados(membros):
    """Partes ligadas entre si pela conjugação informada na SIGLA (cada parte = um veículo)."""
    com_info = [m for m in membros if m["dupla"]]
    partes = []
    for m in com_info:
        ligadas = [p for p in partes if any(_mesma_conjugacao(m, x) for x in p)]
        novo = [m]
        for p in ligadas:
            novo += p
            partes.remove(p)
        partes.append(novo)
    return partes


def _marcar_grupos_veiculo(regs):
    """Agrupa os serviços comerciais que formam UM veículo físico, para TODAS as classes de veículo da frota.
    Chave do grupo (SEM o número do serviço): mesma data, mesmo horário, mesma origem (obrigatoriamente idêntica),
    mesmo destino e mesma plataforma. O número do serviço NÃO entra na chave: há serviços conjugados que não são
    sequenciais (ex.: 3028/3029/3031, DOUBLE 3012/3018).
      * Com conjugação na SIGLA (qualquer veículo): os serviços ligados pela conjugação formam o grupo; a conjugação
        separa veículos diferentes que tenham a mesma chave e confirma/contradiz a composição.
      * Sem conjugação: só DD e DOUBLE (vendidos sempre em vários serviços) se agrupam pela chave.
    Capacidade consolidada, plataforma e conflitos passam a considerar o veículo, não cada serviço."""
    pool = {}
    for r in regs:
        if r["servico"] and r["t"] is not None and r["data"] and r["origem_nome"] and r["destino_nome"]:
            chave = (r["data"], r["origem_nome"], r["destino_nome"], r["t"], r["plataforma_raw"])
            pool.setdefault(chave, []).append(r)
    for g in pool.values():
        if len({m["servico"] for m in g}) < 2:
            continue
        partes = _componentes_conjugados(g)
        livres = []                                   # serviços sem conjugação própria
        for m in g:
            if m["dupla"]:
                continue
            dona = next((p for p in partes if any(m["servico"] in _membros(x) for x in p)), None)
            if dona is not None:                      # a SIGLA de outro serviço cita este (junção ambígua perdeu a dupla)
                dona.append(m)
            elif _elegivel_sem_conjugacao(m):
                livres.append(m)
        for membros in partes + [livres]:
            membros = sorted(membros, key=lambda m: _ordem_servico(m["servico"]))
            if len({m["servico"] for m in membros}) < 2:
                continue
            if not any(m["dupla"] for m in membros) and not any(_tem_evidencia_multi(m) for m in membros):
                continue                              # sem conjugação, só DD/DOUBLE agrupam pela chave
            grupo = _montar_grupo(membros)
            for m in membros:
                m["grupo_veiculo"] = grupo
                m["pares_veiculo"] = [q["servico"] for q in membros if q["servico"] != m["servico"]]
    for r in regs:
        r["par_veiculo"] = ", ".join(dict.fromkeys(r["pares_veiculo"])) or None


def _aplicar_contexto_grupo(regs):
    """Reflete o grupo em cada serviço, preservando-os individualmente (cap. TTBS e classe comercial próprias)."""
    for r in regs:
        g = r["grupo_veiculo"]
        if not g:
            continue
        if r["juncao"] == "ok" and g["classes_veiculo"]:
            r["cap_sigla"] = g["cap_sigla"]
        r["diferenca_capacidade"] = g["diferenca"]
        if cl.eh_componente_multi(r["classe"]) and g["modo"] in ("contextual", "grupo_divergente"):
            r["classe_resultado_individual"] = r["classe_resultado"]
            if g["modo"] == "contextual":
                r["classe_resultado"] = cl.PODE
                r["classe_escalada"] = cl.classe_no_grupo(r["classe"], g["classes_veiculo"]) or r["classe_escalada"]
            else:
                r["classe_resultado"] = cl.NAO_PODE


def _situacao_classe(r):
    res = r["classe_resultado"]
    if res == cl.NAO_PODE:
        return "Divergência de classe"
    if res in (cl.PODE_AST, cl.SEM_REGRA):
        return "Checagem necessária"
    if res == "N/A":
        return "Não se aplica"
    if res == cl.PODE:
        return "Compatível"
    if r["classe"] and not cl.classes_vendidas(r["classe"]):
        return "Classe não identificada"
    if r["juncao"] == "ok" and r["frota"] and not r["classes_escaladas"]:
        return "Frota não mapeada"
    return None


def capacidade_sigla(classes) -> int | None:
    if not classes:
        return None
    lista = [classes] if isinstance(classes, str) else list(classes)
    caps = {cl.capacidade_da_classe(cl.normalizar_classe(c) or c) for c in lista}
    return caps.pop() if len(caps) == 1 else None


def normalizar(df: pd.DataFrame) -> list[dict]:
    """DataFrame (planilha hoje, banco depois) -> lista de registros padronizados."""
    mapa = {c: _chave(c) for c in df.columns if _chave(c)}
    d = df.rename(columns=mapa)
    regs = []

    for i, row in d.iterrows():
        g = lambda k: row.get(k) if k in d.columns else None

        servico = _id(g("servico")) or ""
        data = para_data(g("data"))
        o_nome, d_nome = nome_local(g("origem")), nome_local(g("destino"))

        tipo_ttbs = _texto(g("tipo_ttbs"))
        tipo_servico_sigla = _texto(g("tipo_servico_sigla"))
        extra = _eh_extra(tipo_ttbs) or _eh_extra(tipo_servico_sigla, sigla=True)

        regs.append({
            "linha_excel": para_int(g("linha_excel")) or int(i) + 2,
            "servico": servico,
            "dupla": _texto(g("dupla")),
            "par_veiculo": None,
            "pares_veiculo": [],
            "grupo_veiculo": None,

            "extra": extra,
            "tipo_ttbs": tipo_ttbs,
            "tipo_servico_sigla": tipo_servico_sigla,

            "linha": _texto(g("linha")),
            "data": data,
            "data_br": datetime.strptime(data, "%Y-%m-%d").strftime("%d/%m/%Y") if data else None,

            "origem_nome": o_nome,
            "destino_nome": d_nome,
            "trajeto": f"{o_nome} → {d_nome}" if o_nome and d_nome else o_nome,
            "usa_plat": eh_vitoria(o_nome),          # plataforma só vale para origem VITÓRIA - ES

            "horario": _texto(g("horario")),
            "t": para_minutos(g("horario")),

            "cap_ttbs": para_int(g("cap_ttbs")),
            "cap_sigla": None,
            "poltronas_a_liberar": None,

            "classe": _texto(g("classe")),
            "frota": _texto(g("frota")),
            "juncao": _texto(g("juncao")) or "ok",

            "plataforma_raw": _texto(g("plataforma")),
            "plataforma": para_int(g("plataforma")),

            "dur": para_int(g("duracao")) or 0,
        })

    for r in regs:
        ver = cl.avaliar(r["classe"], r["frota"])
        r["classe_escalada"] = ver["escalada"]
        r["classes_escaladas"] = ver["escalada_classes"]
        r["classe_vendida"] = ver["vendida"]
        r["classe_resultado"] = ver["resultado"]
        r["eh_double"] = cl.DBL35 in ver["escalada_classes"]          # serviço avulso de DOUBLE: sem comparação numérica
        r["cap_sigla"] = capacidade_sigla(ver["escalada_classes"])

        r["diferenca_capacidade"] = (
            r["cap_sigla"] - r["cap_ttbs"]
            if r["cap_sigla"] is not None and r["cap_ttbs"] is not None
            else None
        )

    # NÃO SE APLICA: frota/classe fora da auditoria. Não aparece no dashboard, nos cards nem nas contagens e não
    # participa de nenhuma regra (inclusive conflitos de plataforma).
    regs = [r for r in regs if not _nao_se_aplica(r)]

    _marcar_grupos_veiculo(regs)      
    _aplicar_contexto_grupo(regs)

    for r in regs:
        dif = r["diferenca_capacidade"]
        r["poltronas_a_liberar"] = dif if dif is not None and dif > 0 else None      # SIGLA − Totalbus > 0
        r["classe_situacao"] = _situacao_classe(r)
        r["obs_plataforma"] = (
            "Plataforma sazonal (20, 28, 29 e 30): só podem ser escaladas de dezembro a janeiro, após as 22h. "
            "Observação informativa, sem validação."
            if r["usa_plat"] and r["plataforma"] in PLATAFORMAS_SAZONAIS else None)
    return regs


# ---------- tempo ----------
def _base(r, datado):
    return date.fromisoformat(r["data"]).toordinal() * DIA + r["t"] if datado else r["t"]


def _sobrepoe(a, b, datado) -> bool:
    return any(a[0] <= b[1] + s and b[0] + s <= a[1] for s in ((0,) if datado else (-DIA, 0, DIA)))


def _janela_conflita(x, o, janela) -> bool:
    datado = bool(x["data"] and o["data"])
    a, b = _base(x, datado), _base(o, datado)
    folga = janela - 1                  # exatamente `janela` minutos de intervalo NÃO conflita
    return _sobrepoe((a - folga, a + folga), (b, b + o["dur"]), datado)


def _mesmo_veiculo(a, b) -> bool:
    """Serviço conjugado (dupla) e serviços do mesmo grupo DD usam o mesmo veículo físico: não conflitam entre si."""
    if a is b:
        return True
    ma, mb = _membros(a), _membros(b)
    return bool(
        b["servico"] in ma or a["servico"] in mb            # um serviço aparece na conjugação do outro
        or (a["dupla"] and a["dupla"] == b["dupla"])        # mesmo identificador de conjugação preenchido
        or (ma & mb and a["servico"] in ma and b["servico"] in mb)
        or b["servico"] in a["pares_veiculo"] or a["servico"] in b["pares_veiculo"]
    )


def _occ(regra, sev, regs, msg, **extra):
    servs = sorted({r["servico"] for r in regs})
    return {"id": f"{regra}:{'|'.join(servs)}", "regra": regra, "severidade": sev,
            "servicos": servs, "linhas": [r["linha_excel"] for r in regs], "mensagem": msg, **extra}


def analisar(regs: list[dict]) -> list[dict]:
    out, vistos, frota_nm_grupo = [], set(), {}

    def add(o):
        if o["id"] not in vistos:
            vistos.add(o["id"])
            out.append(o)

    # Regra A: validações individuais de cada serviço
    for r in regs:
        # 1. horário
        if r["t"] is None:
            add(_occ("HORARIO_INVALIDO", "dados", [r],
                     "Horário ausente ou inválido: não é possível validar horário/plataforma."))

        # 2. junção SIGLA x Totalbus
        if r["juncao"] == "ambigua":
            add(_occ("JUNCAO_AMBIGUA", "dados", [r],
                     f"Mais de um registro encontrado para o identificador de serviço {r['servico']}: conferir o cruzamento."))
        elif r["juncao"] == "sem_correspondencia":
            add(_occ("SEM_CORRESPONDENCIA", "dados", [r],
                     f"Serviço {r['servico']} vendido no Totalbus sem correspondente na escala da SIGLA."))
        cruzou = r["juncao"] == "ok"      # sem SIGLA associada não há frota para comparar

        res = r["classe_resultado"]
        vendida = r["classe_vendida"]
        a, c = r["cap_sigla"], r["cap_ttbs"]
        nao_se_aplica = _sem_aplicacao(r)
        g = r["grupo_veiculo"]
        # serviço que é pedaço de um veículo DD: a classe é avaliada no contexto do grupo (uma única avaliação)
        no_contexto = bool(g) and g["modo"] in ("contextual", "grupo_divergente") and cl.eh_componente_multi(r["classe"])

        # 3. capacidade. Serviço que pertence a um veículo (grupo): comparada no grupo, abaixo, com a capacidade
        #    consolidada. DOUBLE avulso (sem grupo) fica fora da comparação numérica.
        if cruzou and not nao_se_aplica and (not r["eh_double"] or g):
            if c is None:
                add(_occ("DADOS_INSUFICIENTES", "dados", [r], "Capacidade TTBS ausente: comparação não realizada."))
            elif a is None and not r["frota"]:
                add(_occ("DADOS_INSUFICIENTES", "dados", [r], "Frota SIGLA ausente: capacidade SIGLA indisponível."))
            elif g:
                pass
            elif a is not None and a < c:
                add(_occ("CAP_NEG", "critico", [r],
                         f"Vendeu {c} lugares (TTBS), mas escalou veículo de {a} assentos (SIGLA): resultado {a - c}.",
                         resultado=a - c))
            elif a is not None and a > c and res is None:
                add(_occ("CAP_POS", "checagem", [r],
                         "CHECAR COLUNA CLASSE DO VEÍCULO (classe não identificada: faltam informações para validar a compatibilidade).",
                         resultado=a - c))

        # 4. classe vendida (TTBS) reconhecida? (CAMA INDIVIDUAL / DD - CONVENCIONAL são reconhecidas no grupo DD)
        if r["classe"] and not cl.classes_vendidas(r["classe"]) and not no_contexto:
            add(_occ("CLASSE_DESCONHECIDA", "dados", [r],
                     f"Classe (TTBS) '{r['classe']}' não identificada na tabela de classes."))

        # 5. frota SIGLA mapeada? (grupo DD: uma única ocorrência para o veículo)
        if cruzou and r["frota"] and not r["classes_escaladas"]:
            if g:
                frota_nm_grupo.setdefault(id(g), []).append(r)
            else:
                add(_occ("FROTA_NAO_MAPEADA", "dados", [r],
                         f"Frota SIGLA '{r['frota']}' não consta na tabela classe x frota."))

        # 6. compatibilidade de classe (regra interna do backend; a interface só mostra a situação operacional)
        if cruzou and not nao_se_aplica and not no_contexto:
            if res == cl.NAO_PODE:
                add(_occ("CLASSE_INF", "critico", [r],
                         f"Vendeu {vendida} (TTBS), mas a frota {r['frota']} é {r['classe_escalada']}: "
                         "divergência de classe."))
            elif res == cl.SEM_REGRA:
                add(_occ("CLASSE_SEM_MATRIZ", "checagem", [r],
                         f"{vendida} (TTBS) × {r['classe_escalada']} (frota {r['frota']}): "
                         "compatibilidade de classe não definida, validar manualmente."))
            elif res == cl.PODE_AST:
                add(_occ("CLASSE_CHECAGEM", "checagem", [r],
                         f"{vendida} (TTBS) × {r['classe_escalada']} (frota {r['frota']}): "
                         "checagem necessária da classe do veículo."))

        # 7. plataforma: somente origem VITÓRIA - ES (20 a 30; 20, 28, 29 e 30 têm apenas observação explicativa)
        if r["usa_plat"]:
            if r["plataforma_raw"] is None:
                add(_occ("PLAT_AUSENTE", "critico", [r], "Serviço sem plataforma cadastrada: definir ou validar."))
            elif r["plataforma"] not in PLATAFORMAS_VALIDAS:
                add(_occ("PLAT_INVALIDA", "critico", [r],
                         f"Plataforma '{r['plataforma_raw']}' fora do intervalo "
                         f"{min(PLATAFORMAS_VALIDAS)}-{max(PLATAFORMAS_VALIDAS)}."))

    for membros in frota_nm_grupo.values():
        g = membros[0]["grupo_veiculo"]
        add(_occ("FROTA_NAO_MAPEADA", "dados", membros,
                 f"Frota SIGLA '{membros[0]['frota']}' não consta na tabela classe x frota "
                 f"(veículo {_rotulo_grupo(g)})."))

    # Veículos (grupos): UMA avaliação por veículo, com a capacidade consolidada dos serviços integrantes
    grupos = {}
    for r in regs:
        if r["grupo_veiculo"]:
            grupos.setdefault(id(r["grupo_veiculo"]), []).append(r)
    for membros in grupos.values():
        g = membros[0]["grupo_veiculo"]
        rot = _rotulo_grupo(g)
        partes = " + ".join(f"{p['servico']}={p['cap_ttbs']}" for p in g["partes"])
        if g["modo"] == "grupo_divergente":
            add(_occ("CLASSE_INF", "critico", membros,
                     f"Veículo {rot} vendido como DD/DOUBLE no Totalbus, mas a frota {membros[0]['frota'] or '—'} "
                     f"é {' / '.join(g['classes_veiculo'])}: divergência de classe."))
        if not g["completo"] and any(m["juncao"] == "ok" for m in membros):
            add(_occ("DADOS_INSUFICIENTES", "dados", membros,
                     f"Veículo {rot}: a conjugação da SIGLA cita {'/'.join(g['conjugacao_servicos'])}, mas só "
                     f"{'/'.join(g['servicos'])} atendem aos critérios de agrupamento (data, horário, origem, destino e "
                     "plataforma). Capacidade consolidada não comparada."))
        if g["auditavel"]:
            a, c = g["cap_sigla"], g["cap_ttbs_total"]
            if a < c:
                add(_occ("CAP_NEG", "critico", membros,
                         f"Veículo {rot}: vendeu {c} lugares consolidados no Totalbus ({partes}), mas escalou "
                         f"veículo de {a} assentos (SIGLA): resultado {a - c}.", resultado=a - c))
            elif a > c and any(m["classe_resultado"] is None for m in membros):
                add(_occ("CAP_POS", "checagem", membros,
                         "CHECAR COLUNA CLASSE DO VEÍCULO (classe não identificada: faltam informações para validar "
                         "a compatibilidade).", resultado=a - c))

    # Regra B (9-11): agrupa por data/horário/plataforma, une serviços do mesmo veículo físico e só então compara
    grupos = {}
    for r in regs:
        if r["usa_plat"] and r["t"] is not None and r["plataforma"] in PLATAFORMAS_VALIDAS:
            grupos.setdefault((r["data"], r["t"], r["plataforma"]), []).append(r)

    for (_, _, p), g in grupos.items():
        veic = []
        for x in g:
            for v in veic:
                if any(_mesmo_veiculo(x, m) for m in v):
                    v.append(x)
                    break
            else:
                veic.append([x])
        if len(veic) > 1:
            add(_occ("PLAT_REPETIDA", "critico", g,
                     f"Serviços {', '.join(x['servico'] for x in g)} no mesmo horário ({g[0]['horario']}) na plataforma {p}.",
                     plataforma=p, horario=g[0]["horario"]))

    # Regra C (12): EXTRA exige intervalo mínimo de 20 minutos na plataforma (20 min exatos é aceito)
    for x in regs:
        if not x["usa_plat"] or not x["extra"] or x["t"] is None or x["plataforma"] not in PLATAFORMAS_VALIDAS:
            continue
        conf = [o for o in regs
                if o is not x and o["usa_plat"] and o["t"] is not None and o["plataforma"] == x["plataforma"]
                and not _mesmo_veiculo(x, o) and _janela_conflita(x, o, JANELA_EXTRA_MIN)]
        if conf:
            add(_occ("EXTRA_JANELA", "critico", [x] + conf,
                     f"EXTRA {x['servico']} ({x['horario']}) conflita com {', '.join(o['servico'] for o in conf)} "
                     f"na plataforma {x['plataforma']}: intervalo inferior a {JANELA_EXTRA_MIN} min entre os veículos.",
                     plataforma=x["plataforma"], horario=x["horario"]))
    return out


_ORDEM_SEV = {"critico": 3, "checagem": 2, "dados": 1}
SITUACAO = {"critico": "INCONSISTÊNCIA", "checagem": "CHECAGEM NECESSÁRIA", "dados": "DADOS PENDENTES", None: "CORRETO"}


def classificar_servicos(regs: list[dict], ocorrencias: list[dict]) -> None:
    """Define a Situação de cada serviço NO BACKEND (a interface só exibe).
    Prioridade: INCONSISTÊNCIA (crítica) > CHECAGEM NECESSÁRIA > DADOS PENDENTES > CORRETO."""
    por_servico = {}
    for o in ocorrencias:
        for sv in o["servicos"]:
            por_servico.setdefault(sv, []).append(o)
    for r in regs:
        os_ = por_servico.get(r["servico"], [])
        pior = max((o["severidade"] for o in os_), key=lambda s: _ORDEM_SEV[s], default=None)
        r["severidade"] = pior
        r["situacao"] = SITUACAO[pior]

        r["ocorrencias"] = [o["id"] for o in os_]


def agrupar_por_card(ocorrencias: list[dict]) -> dict:
    return {card: [o for o in ocorrencias if o["regra"] in regras] for card, regras in CARDS.items()}


def plataformas_livres(regs, hora, data=None) -> list[dict]:
    """Plataformas 20-30 livres: sem veículo com menos de 20 min de intervalo (20 min exatos é aceito). Só considera serviços com origem VITORIA - ES."""
    t = para_minutos(hora)
    if t is None:
        raise ValueError("Hora inválida")
    q = {"data": para_data(data), "t": t}
    res = []
    for p in PLATAFORMAS_VALIDAS:
        ocup = [r["servico"] for r in regs if r["usa_plat"] and r["plataforma"] == p and r["t"] is not None
                and _janela_conflita(q, r, JANELA_EXTRA_MIN)]
        res.append({"plataforma": p, "livre": not ocup, "ocupada_por": ocup})
    return res
