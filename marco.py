import csv, io, json, pathlib
from datetime import datetime

ARQ = pathlib.Path(__file__).parent / "marco_do_dia.json"
VERSAO = 2
MAX_DIAS = 14
# Dados do serviço que sustentam as regras: se mudarem, há evidência de que a escala/venda foi alterada.
CAMPOS = ("frota", "classe", "cap_ttbs", "cap_sigla", "plataforma_raw", "horario", "juncao", "origem_nome",
          "destino_nome", "dupla")
ROTULO = {"frota": "Frota SIGLA", "classe": "Classe (TTBS)", "cap_ttbs": "Capacidade Totalbus",
          "cap_sigla": "Capacidade SIGLA", "plataforma_raw": "Plataforma", "horario": "Horário", "juncao": "Cruzamento",
          "origem_nome": "Origem", "destino_nome": "Destino", "dupla": "Conjugação", "grupo": "Grupo DD"}


def _ler():
    try:
        dados = json.loads(ARQ.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"versao": VERSAO, "dias": {}}
    if not isinstance(dados, dict) or dados.get("versao") != VERSAO:      # formato antigo: não reaproveita
        return {"versao": VERSAO, "dias": {}}
    return dados


def _gravar(todos):
    dias = todos.get("dias", {})
    for antigo in sorted(dias)[:-MAX_DIAS]:
        del dias[antigo]
    try:
        ARQ.write_text(json.dumps(todos, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def _foto(servicos_ids, por_servico):
    """Retrato dos dados dos serviços de uma ocorrência (None para serviço que não está na base)."""
    out = {}
    for s in servicos_ids:
        r = por_servico.get(s)
        if r is None:
            out[s] = None
            continue
        f = {c: r.get(c) for c in CAMPOS}
        f["grupo"] = (r.get("grupo_veiculo") or {}).get("id")
        out[s] = f
    return out


def _diferencas(antes, depois):
    dif = []
    for s, a in antes.items():
        b = depois.get(s)
        if a is None or b is None:
            continue
        for campo, va in a.items():
            vb = b.get(campo)
            if va != vb:
                dif.append(f"serviço {s} · {ROTULO.get(campo, campo)}: {va if va not in (None, '') else '—'} → "
                           f"{vb if vb not in (None, '') else '—'}")
    return dif


def _decidir(reg, por_servico):
    """Decide o destino de uma ocorrência pendente que não foi mais detectada: (estado, motivo, evidência)."""
    if por_servico is None or not reg.get("foto"):
        return "a_confirmar", "sem dados da varredura para comparar", []
    servs = reg["servicos"]
    ausentes = [s for s in servs if s not in por_servico]
    if ausentes:
        return ("a_confirmar", f"serviço(s) {', '.join(ausentes)} não aparece(m) mais na base: sumir da consulta "
                               "não comprova correção", [])
    atual = _foto(servs, por_servico)
    sem_cruzamento = [s for s in servs if atual[s]["juncao"] != "ok" and (reg["foto"].get(s) or {}).get("juncao") == "ok"]
    if sem_cruzamento:
        return ("a_confirmar", f"serviço(s) {', '.join(sem_cruzamento)} deixou(aram) de cruzar com a SIGLA: a "
                               "ocorrência não pôde mais ser avaliada", [])
    evid = _diferencas(reg["foto"], atual)
    if evid:
        return "corrigida", "mudança de dados confirmada", evid
    return ("a_confirmar", "a ocorrência deixou de ser detectada sem mudança nos dados dos serviços "
                           "(possível ajuste de regra ou de leitura da base)", [])


def _estado_do_dia(todos, hoje, data_analise):
    return todos["dias"].setdefault(hoje, {}).setdefault(
        data_analise or "-", {"primeira": None, "ultima": None, "registros": {}})


def _resumo(est, hoje, data_analise, hora):
    regs = est["registros"].values()
    total = len(est["registros"])
    corr = sum(1 for r in regs if r["estado"] == "corrigida")
    conf = sum(1 for r in regs if r["estado"] == "a_confirmar")
    return {"data": hoje, "data_analise": data_analise, "detectadas": total, "corrigidas": corr,
            "pendentes": total - corr, "a_confirmar": conf, "primeira_varredura": est["primeira"],
            "ultima_varredura": hora, "meta": 0}


def resumo_vazio():
    """Marco sem varredura (nenhuma data na janela D+1..D+5)."""
    return {"data": None, "data_analise": None, "detectadas": 0, "corrigidas": 0, "pendentes": 0, "a_confirmar": 0,
            "primeira_varredura": None, "ultima_varredura": None, "meta": 0}


def atualizar(ocorrencias, data_analise="", agora=None, gravar=True, servicos=None):
    """Registra a varredura. `servicos` = registros normalizados da varredura (necessários para confirmar correções)."""
    agora = agora or datetime.now()
    hoje, hora = agora.strftime("%Y-%m-%d"), agora.strftime("%H:%M")
    todos = _ler()
    est = _estado_do_dia(todos, hoje, data_analise)
    est["primeira"] = est["primeira"] or hora
    por_servico = {r["servico"]: r for r in servicos} if servicos is not None else None
    atuais = {o["id"]: o for o in ocorrencias if o["severidade"] != "dados"}

    for i, o in atuais.items():
        reg = est["registros"].get(i)
        foto = _foto(o["servicos"], por_servico) if por_servico is not None else {}
        if reg is None:
            est["registros"][i] = {"visto": hora, "regra": o["regra"], "servicos": o["servicos"],
                                   "mensagem": o["mensagem"], "estado": "pendente", "resolvido": None,
                                   "confirmacao": None, "motivo": None, "evidencia": [], "foto": foto,
                                   "historico": [{"hora": hora, "evento": "detectada"}]}
            continue
        if reg["estado"] != "pendente":                               # voltou a ser detectada: reabre
            reg["historico"].append({"hora": hora, "evento": f"reaberta (estava {reg['estado']})"})
            reg.update(estado="pendente", resolvido=None, confirmacao=None, motivo=None, evidencia=[])
        reg["mensagem"] = o["mensagem"]
        if foto:
            reg["foto"] = foto                                         # último retrato com a ocorrência pendente

    for i, reg in est["registros"].items():
        if i in atuais or reg["estado"] != "pendente":
            continue
        estado, motivo, evid = _decidir(reg, por_servico)
        reg["estado"], reg["motivo"], reg["evidencia"] = estado, motivo, evid
        if estado == "corrigida":
            reg["resolvido"], reg["confirmacao"] = hora, "automatica"
        reg["historico"].append({"hora": hora, "evento": estado, "motivo": motivo})

    est["ultima"] = hora
    if gravar:
        _gravar(todos)
    return _resumo(est, hoje, data_analise, hora)


def estado_ocorrencia(id_ocorrencia, data_analise="", agora=None):
    """Estado registrado hoje para a ocorrência (ou None)."""
    agora = agora or datetime.now()
    est = _ler()["dias"].get(agora.strftime("%Y-%m-%d"), {}).get(data_analise or "-")
    reg = est["registros"].get(id_ocorrencia) if est else None
    return None if reg is None else {k: reg[k] for k in ("estado", "motivo", "evidencia", "confirmacao", "resolvido")}


def confirmar(id_ocorrencia, data_analise="", agora=None, gravar=True):
    """Confirmação manual do analista para uma ocorrência 'a confirmar'. Devolve True se confirmou."""
    agora = agora or datetime.now()
    hoje, hora = agora.strftime("%Y-%m-%d"), agora.strftime("%H:%M")
    todos = _ler()
    reg = _estado_do_dia(todos, hoje, data_analise)["registros"].get(id_ocorrencia)
    if reg is None or reg["estado"] != "a_confirmar":
        return False
    reg.update(estado="corrigida", resolvido=hora, confirmacao="manual")
    reg["evidencia"] = list(reg["evidencia"]) + ["confirmação manual do analista"]
    reg["historico"].append({"hora": hora, "evento": "confirmada manualmente"})
    if gravar:
        _gravar(todos)
    return True


# ------------------------------- exportação -------------------------------
def dia_anterior(todos, hoje):
    """Último dia ANTERIOR a `hoje` com varredura registrada (None se não houver)."""
    return max((d for d in todos.get("dias", {}) if d < hoje), default=None)


def corrigidos(referencia="atual", data_analise=None, agora=None):
    """Corrigidos CONFIRMADOS (com evidência ou confirmação manual). referencia: anterior | atual | ambos.
    'atual' = posição de encerramento do dia atual (última varredura registrada)."""
    agora = agora or datetime.now()
    hoje = agora.strftime("%Y-%m-%d")
    todos = _ler()
    dias = []
    if referencia in ("anterior", "ambos"):
        dias.append(("Dia anterior", dia_anterior(todos, hoje)))
    if referencia in ("atual", "ambos"):
        dias.append(("Dia atual (encerramento)", hoje))
    linhas = []
    for rotulo, dia in dias:
        subs = sorted(todos.get("dias", {}).get(dia, {}).items()) if dia else []
        for sub, est in subs:
            if data_analise and sub != data_analise:
                continue
            for i, r in sorted(est["registros"].items()):
                if r["estado"] != "corrigida":
                    continue
                linhas.append({
                    "referencia": rotulo, "dia": dia, "data_escala": None if sub == "-" else sub, "id": i,
                    "regra": r["regra"], "servicos": ", ".join(r["servicos"]), "detectada_as": r["visto"],
                    "corrigida_as": r["resolvido"], "confirmacao": r["confirmacao"],
                    "evidencia": " | ".join(r["evidencia"]), "ocorrencia": r.get("mensagem", ""),
                    "ultima_varredura_do_dia": est["ultima"]})
    return linhas


_COLUNAS = [("Referência", "referencia"), ("Dia da varredura", "dia"), ("Data da escala", "data_escala"),
            ("Ocorrência (código)", "regra"), ("Serviços", "servicos"), ("Detectada às", "detectada_as"),
            ("Corrigida às", "corrigida_as"), ("Confirmação", "confirmacao"), ("Evidência da mudança", "evidencia"),
            ("Descrição", "ocorrencia"), ("Última varredura do dia", "ultima_varredura_do_dia")]


def para_csv(linhas) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow([c for c, _ in _COLUNAS])
    for l in linhas:
        w.writerow([l.get(k) if l.get(k) is not None else "" for _, k in _COLUNAS])
    return buf.getvalue()
