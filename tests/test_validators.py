"""Testes das regras de auditoria. Rodam com `pytest` ou `python tests/test_validators.py`."""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
import pandas as pd
import validators as v, classes as cl, data_source as ds

D = "14/10/2026"
VIX = "VITORIA - ES"
COLS = ["Serviço", "Tipo", "Tipo Serviço", "Data", "Horário", "Origem", "Destino", "Capacidade TTBS",
        "Plataforma", "Serviço dupla (serviço conjugado)", "Frota SIGLA", "Classe (TTBS)", "Juncao"]


def reg(servico, horario="10:00", plat=21, origem=VIX, frota="EXEP46", classe="EXECUTIVO", cap=46,
        tipo="REGULAR", tipo_sigla=None, dupla=None, destino="RIO DE JANEIRO - RJ", data=D, juncao="ok"):
    return [servico, tipo, tipo_sigla, data, horario, origem, destino, cap, plat, dupla, frota, classe, juncao]


def run(*rows):
    regs = v.normalizar(pd.DataFrame(list(rows), columns=COLS))
    occ = v.analisar(regs)
    v.classificar_servicos(regs, occ)
    return regs, occ


def regras(occ):
    return {o["regra"] for o in occ}


# ---------- capacidade ----------
def test_capacidade_derivada_da_classe():
    assert v.capacidade_sigla("EXECUTIVO 46") == 46 and v.capacidade_sigla("DD LEITO CAMA 54") == 54
    assert v.capacidade_sigla("DOUBLE 35") == 35 and v.capacidade_sigla("NÃO SE APLICA") is None

def test_cap_neg_critica():
    _, occ = run(reg("1", frota="PLUS", classe="SEMILEITO", cap=46))       # 42 escalado x 46 vendido
    o = [o for o in occ if o["regra"] == "CAP_NEG"][0]
    assert o["severidade"] == "critico" and o["resultado"] == -4

def test_cap_maior_com_matriz_resolvida_nao_alerta():
    _, occ = run(reg("1", frota="EXEP46", classe="CONVENCIONAL", cap=44))   # 46 x 44 e matriz = PODE
    assert "CAP_POS" not in regras(occ) and not occ

def test_cap_pos_quando_matriz_nao_resolve():
    _, occ = run(reg("1", frota="EXEP46", classe="CAMA INDIVIDUAL", cap=40))
    assert "CAP_POS" in regras(occ)

def test_double_avulso_nao_compara_capacidade():
    # um serviço de DOUBLE sozinho é só um pedaço do veículo (7 de 35): não gera "poltronas a liberar" nem CAP_NEG
    regs, occ = run(reg("1", frota="DOUBLE", classe="DOUBLE LEITO", cap=7))
    assert regs[0]["cap_sigla"] == 35 and regs[0]["eh_double"] and regs[0]["grupo_veiculo"] is None
    assert not regras(occ) & {"DADOS_INSUFICIENTES", "CAP_NEG", "CAP_POS"}

def test_dados_insuficientes_sem_cap_ttbs():
    _, occ = run(reg("1", cap=None))
    assert "DADOS_INSUFICIENTES" in regras(occ)

# ---------- capacidade: diferença SIGLA − Totalbus (Ocupação não participa da auditoria) ----------
def test_diferenca_capacidade_e_poltronas_a_liberar():
    regs, occ = run(reg("1", frota="EXEP46", classe="CONVENCIONAL", cap=44))           # 46 x 44
    assert regs[0]["diferenca_capacidade"] == 2 and regs[0]["poltronas_a_liberar"] == 2 and not occ
    regs, occ = run(reg("1", frota="EXEP46", classe="EXECUTIVO", cap=46))              # igual x igual
    assert regs[0]["diferenca_capacidade"] == 0 and regs[0]["poltronas_a_liberar"] is None and not occ
    regs, occ = run(reg("1", frota="PLUS", classe="SEMILEITO", cap=44))                # 42 x 44 = déficit de 2
    assert regs[0]["diferenca_capacidade"] == -2 and regs[0]["poltronas_a_liberar"] is None
    assert [o["resultado"] for o in occ if o["regra"] == "CAP_NEG"] == [-2]

def test_situacao_nao_recebe_sufixo_e_resumo_fecha():
    regs, _ = run(reg("1", frota="EXEP46", classe="CONVENCIONAL", cap=44), reg("2", horario="11:00", plat=22))
    assert [r["situacao"] for r in regs] == ["CORRETO", "CORRETO"]          # situação limpa; liberar é campo próprio
    assert regs[0]["poltronas_a_liberar"] == 2

def test_ocupacao_nao_participa_da_auditoria():
    cols = COLS + ["Ocupação"]
    linha = reg("1", cap=46) + [99]                                         # ocupação absurda: ignorada
    regs = v.normalizar(pd.DataFrame([linha], columns=cols))
    occ = v.analisar(regs)
    assert "ocupacao" not in regs[0] and "assentos_disponiveis" not in regs[0]
    assert not occ and "OCUPACAO_EXCEDIDA" not in {r for c in v.CARDS.values() for r in c}

# ---------- matriz ----------
def test_matriz_orientacao_vendida_x_escalada():
    assert cl.avaliar("CONVENCIONAL", "EXEP46")["resultado"] == cl.PODE         # histórico: EXE46 escalado + CONV vendido
    assert cl.avaliar("SEMILEITO", "PLUS")["resultado"] == cl.PODE
    assert cl.avaliar("EXECUTIVO", "CNV AR P44")["resultado"] == cl.SEM_REGRA   # não cadastrado != NÃO PODE

def test_matriz_pode_asterisco_e_sem_regra():
    antes = dict(cl.MATRIZ[cl.SEMI42])
    cl.MATRIZ[cl.SEMI42][cl.SEMI42] = cl.PODE_AST            # o motor continua tratando PODE* como checagem
    cl.MATRIZ[cl.SEMI42][cl.CONV42] = cl.PODE_AST            # (PLUS = SEMILEITO 42 e CONVENCIONAL 42: mesmo veículo)
    try:
        _, occ = run(reg("1", frota="PLUS", classe="SEMILEITO", cap=42))
        assert [o["severidade"] for o in occ if o["regra"] == "CLASSE_CHECAGEM"] == ["checagem"]
    finally:
        cl.MATRIZ[cl.SEMI42].clear(); cl.MATRIZ[cl.SEMI42].update(antes)
    _, occ = run(reg("1", frota="CNV AR P44", classe="EXECUTIVO", cap=40))
    assert "CLASSE_SEM_MATRIZ" in regras(occ)

def test_matriz_nao_pode_explicito():
    cl.MATRIZ[cl.DBL35][cl.D64] = cl.NAO_PODE
    try:
        _, occ = run(reg("1", frota="DD64 E6 SP", classe="DOUBLE LEITO", cap=20))
        assert "CLASSE_INF" in regras(occ)
    finally:
        del cl.MATRIZ[cl.DBL35][cl.D64]

def test_dd_leito_resolvido_pela_frota():
    assert cl.avaliar("DD - LEITO", "DD54 E6 ES")["vendida"] == cl.D54
    assert cl.avaliar("DD LEITO INDIVIDUAL", "DD L46 SP")["vendida"] == cl.D46
    assert cl.avaliar("DD - LEITO", "DD54 E6 ES")["resultado"] == cl.PODE
    assert cl.avaliar("DD - LEITO", "DD64 E6 SP")["resultado"] == cl.NAO_PODE    # sem interseção: vale o pior caso

def test_pode_nao_mascara_nao_pode():
    assert cl.combinar_resultados([cl.PODE, cl.NAO_PODE]) == cl.NAO_PODE
    assert cl.combinar_resultados([cl.PODE, cl.PODE_AST]) == cl.PODE_AST
    assert cl.combinar_resultados([cl.PODE, cl.SEM_REGRA, cl.PODE]) == cl.SEM_REGRA
    assert cl.combinar_resultados([cl.PODE]) == cl.PODE and cl.combinar_resultados([]) == cl.SEM_REGRA

def test_sufixos_estaduais_so_na_comparacao_auxiliar():
    for f in ("EXEP46", "EXEP46 ES", "EXEP46 BA", "EXEP46 SP", "EXEP46 RJ", "exep46  rj"):
        assert cl.classes_da_frota(f) == {"EXECUTIVO 46"}, f
    assert cl.classes_da_frota("DD54 E6 SP") == {"DD LEITO CAMA 54", "DD SEMILEITO 54", "DD CAMA INDIVIDUAL 54", "DD LEITO INDIVIDUAL 54"}
    regs, _ = run(reg("1", frota="EXEP46 RJ"))
    assert regs[0]["frota"] == "EXEP46 RJ"                                  # texto original preservado
    assert (cl.CLASSE_FROTA["DD LEITO CAMA 54"] == cl.CLASSE_FROTA["DD SEMILEITO 54"] == cl.CLASSE_FROTA["DD CAMA INDIVIDUAL 54"]
            == cl.CLASSE_FROTA["DD LEITO INDIVIDUAL 54"])        # padrões repetidos intencionais

def test_cama_individual_e_dd_convencional_so_no_contexto_do_grupo():
    assert cl.classes_vendidas("CAMA INDIVIDUAL") == set() and cl.classes_vendidas("DD - CONVENCIONAL") == set()
    assert cl.classes_vendidas("DD - SEMILEITO") == {cl.D64}                # nunca mapeado globalmente como DD54
    _, occ = run(reg("1", frota="EXEP46", classe="CAMA INDIVIDUAL", cap=2))
    assert "CLASSE_DESCONHECIDA" in regras(occ)                             # sozinho continua não identificado

def test_constantes_da_matriz_alinhadas():
    assert (cl.DBL35, cl.CONV42, cl.CONV44) == ("DOUBLE 35", "CONVENCIONAL 42", "CONVENCIONAL 44")
    assert cl.capacidade_da_classe(cl.CONV42) == 42 and cl.capacidade_da_classe(cl.DBL35) == 35
    regs, occ = run(reg("1", frota="PLUS 1350", classe="CONVENCIONAL", cap=44))        # 44 em veículo de 42
    assert not regs[0]["eh_double"] and [o["resultado"] for o in occ if o["regra"] == "CAP_NEG"] == [-2]

def test_convencional_42_em_veiculo_de_42_lugares():
    for classe in ("CONVENCIONAL", "CONV C/AR", "CONVENCIONAL 42", "SEMILEITO"):
        for frota in ("PLUS 1350", "PLUS G8 E6", "BUSCO P42", "PLUSG8SP"):
            regs, occ = run(reg("1", frota=frota, classe=classe, cap=42))
            assert not occ and regs[0]["classe_resultado"] == cl.PODE, (classe, frota)
    assert cl.classes_vendidas("CONVENCIONAL") == {cl.CONV44, cl.CONV42}
    assert cl.avaliar("CONVENCIONAL", "PLUS")["vendida"] == "CONVENCIONAL 42"          # a frota decide
    assert cl.avaliar("CONVENCIONAL", "EXEP44")["vendida"] == "CONVENCIONAL 44"
    assert cl.avaliar("CONVENCIONAL 44", "PLUS")["resultado"] == cl.NAO_PODE           # 44 explícito não cabe no PLUS
    assert cl.avaliar("CONVENCIONAL", "EXEP46")["resultado"] == cl.PODE                # histórico preservado
    assert cl.avaliar("CONVENCIONAL", "DOUBLE S10")["resultado"] == cl.NAO_PODE

def test_classes_equivalentes_valem_o_melhor_e_grupos_diferentes_o_pior():
    assert cl.avaliar("EXECUTIVO", "DD54 E6 SP")["resultado"] == cl.PODE               # colunas DD54 sem regra não "votam"
    assert cl.avaliar("CONVENCIONAL", "DD54 E6 SP")["resultado"] == cl.PODE
    assert cl.avaliar("DD - SEMILEITO", "DD54 E6 SP")["resultado"] == cl.NAO_PODE      # explícito na matriz
    assert cl.avaliar("DD - LEITO CAMA", "DD54 E6 SP")["resultado"] == cl.PODE
    assert cl.avaliar("DD - CAMA INDIVIDUAL", "DD54 E6 SP")["resultado"] == cl.PODE    # DD CAMA INDIVIDUAL vendido
    assert cl.avaliar("DD - LEITO CAMA", "EXEP46")["resultado"] == cl.NAO_PODE
    assert cl.combinar_resultados([cl.PODE, cl.NAO_PODE]) == cl.NAO_PODE               # entre grupos: pior caso

def test_classe_e_frota_desconhecidas():
    _, occ = run(reg("1", frota="XYZ", classe="XPTO"))
    assert {"CLASSE_DESCONHECIDA", "FROTA_NAO_MAPEADA"} <= regras(occ)

def test_nao_se_aplica_fica_fora_da_auditoria():
    # frota NÃO SE APLICA: não entra no dashboard, nos cards nem nas regras (inclusive plataforma)
    regs, occ = run(reg("1", frota="FICTICIOES", classe="EXECUTIVO"), reg("2", frota="CARR", classe="EXECUTIVO"),
                    reg("3", frota="EXECP40", classe="EXECUTIVO", plat=None), reg("4", frota="EXEP46", classe="EXECUTIVO"))
    assert [r["servico"] for r in regs] == ["4"] and not occ                  # só o serviço 4 (frota comum)
    # nem conflito de plataforma com um serviço de frota comum no mesmo horário
    regs, occ = run(reg("1", frota="FICTICIOBA", plat=21), reg("2", frota="EXEP46", plat=21))
    assert [r["servico"] for r in regs] == ["2"] and "PLAT_REPETIDA" not in regras(occ)
    # classe vendida NÃO SE APLICA também sai
    regs, _ = run(reg("1", classe="NÃO SE APLICA"))
    assert regs == []
    assert v.agrupar_por_card([]) == {k: [] for k in v.CARDS}

# ---------- plataforma ----------
def test_plataforma_so_para_vitoria():
    _, occ = run(reg("1", origem="SALVADOR - BA", plat=None), reg("2", origem="SALVADOR - BA", plat=99))
    assert not regras(occ) & {"PLAT_AUSENTE", "PLAT_INVALIDA", "PLAT_REPETIDA"}

def test_plataforma_ausente_e_invalida():
    _, occ = run(reg("1", plat=None), reg("2", plat=31, horario="11:00"), reg("3", plat="57 A 60", horario="12:00"),
                 reg("4", plat=19, horario="13:00"))
    assert {o["servicos"][0] for o in occ if o["regra"] == "PLAT_AUSENTE"} == {"1"}
    assert {o["servicos"][0] for o in occ if o["regra"] == "PLAT_INVALIDA"} == {"2", "3", "4"}

def test_plataformas_20_a_30_validas_e_sazonais_so_observacao():
    regs, occ = run(*[reg(str(i), plat=i, horario=f"{i - 10}:00") for i in range(20, 31)])
    assert not regras(occ) & {"PLAT_INVALIDA", "PLAT_AUSENTE"}
    sazonais = {r["plataforma"] for r in regs if r["obs_plataforma"]}
    assert sazonais == {20, 28, 29, 30} and all(r["severidade"] is None for r in regs)

def test_plataforma_repetida_e_conjugado():
    _, occ = run(reg("101"), reg("102"), reg("103", plat=22))
    assert [o["servicos"] for o in occ if o["regra"] == "PLAT_REPETIDA"] == [["101", "102"]]
    # conjugado no formato real da SIGLA (texto com todos os serviços)
    _, occ = run(reg("4243", dupla="4243/4244/4245"), reg("4244", dupla="4243/4244/4245"), reg("4245", dupla="4243/4244/4245"))
    assert "PLAT_REPETIDA" not in regras(occ)
    # dupla simples apontando para o outro serviço
    _, occ = run(reg("1", dupla="2"), reg("2", dupla="1"))
    assert "PLAT_REPETIDA" not in regras(occ)

def dd(servico, classe, cap, horario="06:00", plat=21, frota="DD54 E6 SP", dupla=None, **kw):
    return reg(servico, horario=horario, plat=plat, frota=frota, classe=classe, cap=cap, dupla=dupla, **kw)


def grupo_4141(**kw):
    c = "4141/4142/4143"
    return [dd("4141", "CAMA INDIVIDUAL", 2, dupla=c, **kw), dd("4142", "DD - LEITO CAMA", 6, dupla=c, **kw),
            dd("4143", "DD - SEMILEITO", 46, dupla=c, **kw)]


def test_grupo_dd_exemplo_real_4141_4143():
    regs, occ = run(*grupo_4141())
    g = regs[0]["grupo_veiculo"]
    assert g["servicos"] == ["4141", "4142", "4143"] and g["cap_ttbs_total"] == 54 and g["cap_sigla"] == 54
    assert g["modo"] == "contextual" and g["auditavel"] and g["conjugacao"] == "confirmada"
    assert not occ                                                          # nada de três reprovações individuais
    assert [r["cap_ttbs"] for r in regs] == [2, 6, 46]                      # serviços preservados individualmente
    assert [r["classe_escalada"] for r in regs] == ["DD CAMA INDIVIDUAL 54", "DD LEITO CAMA 54", "DD SEMILEITO 54"]
    assert all(r["diferenca_capacidade"] == 0 and r["situacao"] == "CORRETO" for r in regs)
    assert regs[1]["par_veiculo"] == "4141, 4143"

def test_grupo_dd_dd_convencional_conforme_a_composicao():
    c = "4144/4145/4146"
    regs, occ = run(dd("4144", "CAMA INDIVIDUAL", 2, dupla=c), dd("4145", "DD - LEITO CAMA", 6, dupla=c),
                    dd("4146", "DD - CONVENCIONAL", 46, dupla=c))
    assert not occ and regs[0]["grupo_veiculo"]["cap_ttbs_total"] == 54

def test_grupo_dd_cama_cama_cv_e_leito_individual_sao_pedacos_do_veiculo():
    c = "1240/1241/1242/1243"
    regs, occ = run(dd("1240", "DD - LEITO CAMA", 4, dupla=c), dd("1241", "CAMA INDIVIDUAL", 1, dupla=c),
                    dd("1242", "LEITO INDIVIDUAL", 1, dupla=c), dd("1243", "DD - SEMILEITO", 46, dupla=c))
    assert not occ and regs[0]["grupo_veiculo"]["cap_ttbs_total"] == 52 and all(r["poltronas_a_liberar"] == 2 for r in regs)
    for classe in ("CAMA", "CAMA CV"):
        _, occ = run(dd("840", classe, 8, dupla="0840/0841"), dd("841", "DD - CONVENCIONAL", 46, dupla="0840/0841"))
        assert not occ, classe
    for classe in ("CAMA", "CAMA CV", "LEITO INDIVIDUAL"):                  # fora de um grupo DD: continuam sem identificação
        _, occ = run(reg("1", frota="EXEP46", classe=classe, cap=40))
        assert "CLASSE_DESCONHECIDA" in regras(occ), classe

def test_grupo_dd_capacidade_consolidada_negativa_gera_uma_ocorrencia():
    c = "4141/4142/4143"
    _, occ = run(dd("4141", "CAMA INDIVIDUAL", 4, dupla=c), dd("4142", "DD - LEITO CAMA", 8, dupla=c),
                 dd("4143", "DD - SEMILEITO", 46, dupla=c))                 # 58 vendidos x 54 escalados
    neg = [o for o in occ if o["regra"] == "CAP_NEG"]
    assert len(neg) == 1 and neg[0]["servicos"] == ["4141", "4142", "4143"] and neg[0]["resultado"] == -4
    assert "CLASSE_INF" not in regras(occ)

def test_grupo_dd_poltronas_a_liberar_no_total():
    c = "4138/4139/4140"
    regs, occ = run(dd("4138", "CAMA INDIVIDUAL", 2, dupla=c), dd("4139", "DD - LEITO CAMA", 4, dupla=c),
                    dd("4140", "DD - CONVENCIONAL", 46, dupla=c))           # 52 x 54
    assert not occ and all(r["poltronas_a_liberar"] == 2 for r in regs)

def test_grupo_dd_exige_todos_os_criterios():
    base = grupo_4141()
    assert run(*base)[0][0]["grupo_veiculo"]
    # horário, plataforma, origem ou destino diferentes: não agrupa
    for alterado in (dict(horario="06:05"), dict(plat=22), dict(origem="CAMPOS - RJ"), dict(destino="BELO HORIZONTE - MG")):
        outros = grupo_4141()
        outros[2] = dd("4143", "DD - SEMILEITO", 46, dupla="4141/4142/4143", **{"horario": "06:00", **alterado})
        regs, _ = run(*outros)
        assert regs[2]["grupo_veiculo"] is None, alterado
        assert regs[0]["grupo_veiculo"]["servicos"] == ["4141", "4142"], alterado

def test_grupo_dd_numeracao_nao_entra_na_chave_conjugados_nao_sequenciais():
    c = "3028/3029/3031"                                                    # 3030 não existe: conjugados sem sequência
    regs, occ = run(dd("3028", "DD - LEITO CAMA", 4, dupla=c), dd("3029", "CAMA INDIVIDUAL", 2, dupla=c),
                    dd("3031", "DD - SEMILEITO", 48, dupla=c))
    g = regs[0]["grupo_veiculo"]
    assert g["servicos"] == ["3028", "3029", "3031"] and g["cap_ttbs_total"] == 54 and g["completo"]
    assert not occ and all(r["diferenca_capacidade"] == 0 for r in regs)
    # números distantes, mesma chave, sem conjugação: agrupam pela chave (data/horário/origem/destino/plataforma)
    regs, _ = run(dd("100", "DD - LEITO CAMA", 6, frota="DD54 E6 SP"), dd("900", "DD - SEMILEITO", 48, frota="DD54 E6 SP"))
    assert regs[0]["grupo_veiculo"]["servicos"] == ["100", "900"] and regs[0]["grupo_veiculo"]["cap_ttbs_total"] == 54
    # conjugação cita serviço de outro horário: capacidade consolidada não é comparada
    c = "4141/4142/4144"
    regs, _ = run(dd("4141", "DD - LEITO CAMA", 4, dupla=c), dd("4142", "CAMA INDIVIDUAL", 2, dupla=c),
                  dd("4144", "DD - SEMILEITO", 48, dupla=c, horario="06:30"))
    assert regs[0]["grupo_veiculo"]["completo"] is False and regs[0]["diferenca_capacidade"] is None
    # sem indício de DD não forma grupo, mesmo com a mesma chave
    regs, _ = run(reg("6000", cap=46), reg("6003", cap=46, plat=21))
    assert regs[0]["grupo_veiculo"] is None

def test_grupo_dd_conjugacao_da_sigla_separa_veiculos_diferentes():
    a, b = "4141/4142", "4143/4144"
    regs, _ = run(dd("4141", "DD - LEITO CAMA", 6, dupla=a), dd("4142", "DD - SEMILEITO", 48, dupla=a),
                  dd("4143", "DD - LEITO CAMA", 6, dupla=b), dd("4144", "DD - SEMILEITO", 48, dupla=b))
    assert regs[0]["grupo_veiculo"]["servicos"] == ["4141", "4142"] and regs[2]["grupo_veiculo"]["servicos"] == ["4143", "4144"]

def test_grupo_dd_origem_obrigatoriamente_identica_e_sem_conflito_entre_integrantes():
    regs, occ = run(*grupo_4141())
    assert "PLAT_REPETIDA" not in regras(occ) and "EXTRA_JANELA" not in regras(occ)
    # veículos DD diferentes na mesma plataforma/horário continuam em conflito
    _, occ = run(*grupo_4141(), dd("5000", "DD - LEITO CAMA", 6), dd("5002", "DD - SEMILEITO", 48))
    assert "PLAT_REPETIDA" in regras(occ)

def test_grupo_dd_sobre_veiculo_que_nao_e_dd_diverge_uma_vez():
    c = "4228/4229"
    _, occ = run(dd("4228", "DD - CONVENCIONAL", 16, frota="PLUS1350G8", dupla=c),
                 dd("4229", "DD - SEMILEITO", 48, frota="PLUS1350G8", dupla=c))
    assert [len(o["servicos"]) for o in occ if o["regra"] == "CLASSE_INF"] == [2]
    assert [o["resultado"] for o in occ if o["regra"] == "CAP_NEG"] == [-22]

def test_grupo_dd_nao_se_aplica_fica_fora():
    regs, occ = run(dd("1", "DD - LEITO CAMA", 6, frota="FICTICIOES"), dd("2", "DD - SEMILEITO", 48, frota="FICTICIOES"))
    assert regs == [] and not occ

def test_double_e_um_veiculo_de_varios_servicos_como_o_dd():
    # DOUBLE = LEITO 7 + SEMILEITO 28 = 35 lugares; serviços conjugados e NÃO sequenciais (3012/3018)
    c = "3012/3018"
    regs, occ = run(dd("3012", "DOUBLE SEMILEITO", 28, frota="DOUBLE BA", dupla=c), dd("3018", "DOUBLE LEITO", 7, frota="DOUBLE BA", dupla=c))
    g = regs[0]["grupo_veiculo"]
    assert g["familia"] == "DOUBLE" and g["servicos"] == ["3012", "3018"] and g["modo"] == "contextual"
    assert g["cap_ttbs_total"] == 35 and g["cap_sigla"] == 35 and g["diferenca"] == 0 and not occ
    assert [r["cap_ttbs"] for r in regs] == [28, 7] and regs[0]["par_veiculo"] == "3018"
    # 36 vendidos em 35: uma ocorrência para o veículo
    _, occ = run(dd("3012", "DOUBLE SEMILEITO", 29, frota="DOUBLE BA", dupla=c), dd("3018", "DOUBLE LEITO", 7, frota="DOUBLE BA", dupla=c))
    neg = [o for o in occ if o["regra"] == "CAP_NEG"]
    assert len(neg) == 1 and neg[0]["servicos"] == ["3012", "3018"] and neg[0]["resultado"] == -1
    # sem conjugação na SIGLA, DOUBLE também agrupa pela chave
    regs, occ = run(dd("1", "DOUBLE LEITO", 7, frota="DOUBLE S10"), dd("2", "DOUBLE SEMILEITO", 28, frota="DOUBLE S10"))
    assert regs[0]["grupo_veiculo"]["cap_ttbs_total"] == 35 and not occ
    # vendido como DD em veículo DOUBLE: divergência (uma vez)
    _, occ = run(dd("1", "DOUBLE LEITO", 7, frota="DOUBLE S10"), dd("2", "DD - SEMILEITO", 28, frota="DOUBLE S10"))
    assert [len(o["servicos"]) for o in occ if o["regra"] == "CLASSE_INF"] == [2]

def test_demais_veiculos_conjugados_usam_a_mesma_regra_do_dd():
    # PLUS 42 vendido em dois serviços (convencional 16 + semileito 26): capacidade consolidada, sem "liberar 26"
    c = "2353/2354"
    regs, occ = run(dd("2353", "CONVENCIONAL", 16, frota="PLUS G8 E6", dupla=c), dd("2354", "SEMILEITO", 26, frota="PLUS G8 E6", dupla=c))
    g = regs[0]["grupo_veiculo"]
    assert g["familia"] is None and g["modo"] == "indefinido" and g["cap_ttbs_total"] == 42 and g["cap_sigla"] == 42
    assert regs[0]["diferenca_capacidade"] == 0 and regs[0]["poltronas_a_liberar"] is None and not occ
    assert [r["cap_ttbs"] for r in regs] == [16, 26]                       # cada serviço preservado
    # 46 vendidos em veículo de 42: UMA ocorrência para o veículo
    _, occ = run(dd("2363", "CONVENCIONAL", 16, frota="PLUS G8 E6", dupla="2363/2364"), dd("2364", "SEMILEITO", 30, frota="PLUS G8 E6", dupla="2363/2364"))
    neg = [o for o in occ if o["regra"] == "CAP_NEG"]
    assert len(neg) == 1 and neg[0]["servicos"] == ["2363", "2364"] and neg[0]["resultado"] == -4
    # poltronas a liberar vale para o veículo todo (EXECUTIVO 46: 20 + 24 = 44)
    regs, occ = run(dd("10", "EXECUTIVO", 20, frota="EXEP46", dupla="10/12"), dd("12", "EXECUTIVO", 24, frota="EXEP46", dupla="10/12"))
    assert not occ and all(r["poltronas_a_liberar"] == 2 for r in regs)
    # conjugados NÃO sequenciais (10/12) e sem conflito de plataforma entre eles
    assert "PLAT_REPETIDA" not in regras(occ)

def test_demais_veiculos_sem_conjugacao_nao_agrupam():
    # sem conjugação na SIGLA e sem DD/DOUBLE, serviços de mesma chave continuam independentes
    regs, occ = run(reg("10", frota="EXEP46", cap=46), reg("12", frota="EXEP46", cap=46))
    assert regs[0]["grupo_veiculo"] is None and "PLAT_REPETIDA" in regras(occ)
    # conjugação separa veículos de mesma chave
    regs, _ = run(dd("1", "CONVENCIONAL", 16, frota="PLUS", dupla="1/2"), dd("2", "SEMILEITO", 26, frota="PLUS", dupla="1/2"),
                  dd("3", "CONVENCIONAL", 16, frota="PLUS", dupla="3/4"), dd("4", "SEMILEITO", 26, frota="PLUS", dupla="3/4"))
    assert regs[0]["grupo_veiculo"]["servicos"] == ["1", "2"] and regs[2]["grupo_veiculo"]["servicos"] == ["3", "4"]

def test_grupo_dd_sem_cruzamento_nao_e_validado_contra_a_frota():
    c = "4625/4626"
    regs, occ = run(dd("4625", "DD - LEITO CAMA", 6, frota=None, dupla=c, juncao="ambigua"),
                    dd("4626", "DD - SEMILEITO", 48, frota=None, dupla=c, juncao="ambigua"))
    assert regs[0]["grupo_veiculo"] and not regs[0]["grupo_veiculo"]["auditavel"]
    assert regras(occ) == {"JUNCAO_AMBIGUA"}

def test_par_dd_dois_servicos_e_servico_repetido():
    kw = dict(frota="DD54 E6 ES", classe="DD - LEITO CAMA", cap=27)
    regs, occ = run(reg("5000", **kw), reg("5001", **kw))
    assert regs[0]["par_veiculo"] == "5001" and regs[1]["par_veiculo"] == "5000" and "PLAT_REPETIDA" not in regras(occ)
    regs, occ = run(reg("5000", **kw), reg("5001", horario="10:05", plat=22, **kw))
    assert regs[0]["par_veiculo"] is None
    _, occ = run(reg("6000"), reg("6001"))
    assert "PLAT_REPETIDA" in regras(occ)
    regs, _ = run(reg("5000", **kw), reg("5000", **kw), reg("5001", **kw))
    assert regs[0]["par_veiculo"] == "5001" and regs[1]["par_veiculo"] == "5001"

def test_conjugacao_com_zero_a_esquerda():
    regs, occ = run(reg("521", dupla="0521/0522"), reg("522", dupla="0521/0522"))
    assert "PLAT_REPETIDA" not in regras(occ)

# ---------- EXTRA ----------
def test_extra_identificacao():
    for t in ("EXTRA", "extra", "Extra"):
        assert run(reg("1", tipo=t))[0][0]["extra"]
    assert run(reg("1", tipo="REGULAR", tipo_sigla="2 - Extra"))[0][0]["extra"]
    assert run(reg("1", tipo="REGULAR", tipo_sigla="EXTRA"))[0][0]["extra"]
    for t in ("1 - Extra Fixo", "R - Reforco", "SIM", "S", "1", "TRUE", "X", "0 - Normal"):
        assert not run(reg("1", tipo=t, tipo_sigla=t))[0][0]["extra"], t

def test_extra_janela_20min_e_meia_noite():
    _, occ = run(reg("1", horario="10:15"), reg("2", horario="10:00", tipo="EXTRA"))
    assert "EXTRA_JANELA" in regras(occ)
    _, occ = run(reg("1", horario="10:30"), reg("2", horario="10:00", tipo="EXTRA"))
    assert "EXTRA_JANELA" not in regras(occ)
    _, occ = run(reg("1", horario="00:05", data="15/10/2026"), reg("2", horario="23:50", tipo="EXTRA"))
    assert "EXTRA_JANELA" in regras(occ)
    _, occ = run(reg("1", horario="00:05"), reg("2", horario="23:50", tipo="EXTRA"))   # mesmo dia: não conflita
    assert "EXTRA_JANELA" not in regras(occ)

def test_extra_nao_conflita_com_mesmo_veiculo():
    _, occ = run(reg("1", dupla="1/2"), reg("2", dupla="1/2", tipo="EXTRA"))
    assert "EXTRA_JANELA" not in regras(occ)

def test_extra_fora_de_vitoria_nao_valida_janela():
    _, occ = run(reg("1", origem="SALVADOR - BA"), reg("2", origem="SALVADOR - BA", tipo="EXTRA"))
    assert "EXTRA_JANELA" not in regras(occ)

def test_janela_fixa_e_plataformas_livres_sem_parametro():
    assert v.JANELA_EXTRA_MIN == 20
    regs, _ = run(reg("1", horario="10:00", plat=21))
    livres = {p["plataforma"]: p["livre"] for p in v.plataformas_livres(regs, "10:19", "14/10/2026")}
    assert livres[21] is False and livres[22] is True                       # 19 min: conflito
    livres = {p["plataforma"]: p["livre"] for p in v.plataformas_livres(regs, "10:20", "14/10/2026")}
    assert livres[21] is True                                               # 20 min exatos: aceito
    livres = {p["plataforma"]: p["livre"] for p in v.plataformas_livres(regs, "09:41", "14/10/2026")}
    assert livres[21] is False
    livres = {p["plataforma"]: p["livre"] for p in v.plataformas_livres(regs, "09:40", "14/10/2026")}
    assert livres[21] is True

def test_extra_intervalo_de_20_minutos_exatos_e_aceito():
    _, occ = run(reg("1", horario="10:20"), reg("2", horario="10:00", tipo="EXTRA"))
    assert "EXTRA_JANELA" not in regras(occ)                                # 20 min: ok
    _, occ = run(reg("1", horario="10:19"), reg("2", horario="10:00", tipo="EXTRA"))
    assert "EXTRA_JANELA" in regras(occ)                                    # 19 min: conflito
    _, occ = run(reg("1", horario="09:41"), reg("2", horario="10:00", tipo="EXTRA"))
    assert "EXTRA_JANELA" in regras(occ)
    _, occ = run(reg("1", horario="09:40"), reg("2", horario="10:00", tipo="EXTRA"))
    assert "EXTRA_JANELA" not in regras(occ)

# ---------- situação / cards ----------
def test_situacao_centralizada():
    regs, _ = run(reg("1"), reg("2", frota="CNV AR P44", classe="EXECUTIVO", cap=40, horario="11:00", plat=22),
                  reg("3", cap=60, frota="PLUS", classe="SEMILEITO", horario="12:00", plat=23))
    assert [r["situacao"] for r in regs] == ["CORRETO", "CHECAGEM NECESSÁRIA", "INCONSISTÊNCIA"]

def test_interface_nao_recebe_conceitos_internos_da_matriz():
    regs, occ = run(reg("1", frota="PLUS", classe="SEMILEITO", cap=42), reg("2", frota="CNV AR P44", classe="EXECUTIVO", cap=40, horario="11:00", plat=22),
                    reg("3", frota="PLUS", classe="EXECUTIVO", cap=42, horario="12:00", plat=23), reg("4", frota="EXEP46", classe="CAMA INDIVIDUAL", cap=40, horario="13:00", plat=24),
                    reg("5", frota="EXEP46", classe="SEMILEITO", cap=40, horario="14:00", plat=25))
    textos = " ".join(o["mensagem"] for o in occ).lower()
    for proibido in ("matriz", "não pode", "pode*", "sem regra", "fora da matriz"):
        assert proibido not in textos, proibido
    assert {r["classe_situacao"] for r in regs} <= {"Divergência de classe", "Checagem necessária", "Classe não identificada", "Compatível", None}
    assert regs[1]["classe_resultado"] == cl.SEM_REGRA and regs[4]["classe_resultado"] == cl.NAO_PODE   # interno preservado

def test_cards_incluem_dados():
    _, occ = run(reg("1", horario=None))
    cards = v.agrupar_por_card(occ)
    assert set(cards) == {"capacidade", "classe", "plataforma", "dados"}
    assert [o["regra"] for o in cards["dados"]] == ["HORARIO_INVALIDO"]

# ---------- cruzamento ----------
def _fontes():
    sg = pd.DataFrame({"Serviço": ["10/11", "20", "20", "40", 41, "7000/7001/7002/70"],
                       "Frota": ["EXEP46", "PLUS", "EXEP44", "EXEP46", "EXEP46", "EXEP46"],
                       "Tipo Serviço": ["0 - Normal", "0 - Normal", "0 - Normal", "2 - Extra", "0 - Normal", "0 - Normal"],
                       "Linha": ["1 - A"] * 6})
    tt = pd.DataFrame({"Data": [pd.Timestamp("2026-10-14")] * 7, "Serviço": ["10", "11", "20", "30", "40", "7003", "41"],
                       "Horário": ["10:00"] * 7, "Origem": [VIX] * 7, "Destino": ["X - ES"] * 7,
                       "Classe": ["EXECUTIVO"] * 7, "Capacidade": [46] * 7, "Ocupação": [1] * 7,
                       "Tipo": ["REGULAR"] * 7, "Plataforma": [21, 22, 23, 24, 25, 26, 27]})
    return sg, tt

def test_juntar_resultados():
    sg, tt = _fontes()
    b = ds.juntar(sg, tt).set_index("Serviço")
    assert b.loc["10", "Juncao"] == "ok" and b.loc["30", "Juncao"] == "sem_correspondencia"
    assert b.loc["20", "Juncao"] == "ambigua" and pd.isna(b.loc["20", "Frota SIGLA"])
    assert b.loc["10", "Serviço dupla (serviço conjugado)"] == "10/11"
    assert b.loc["7003", "Juncao"] == "ok"                              # truncamento "70" recuperado como 7003
    assert b.loc["7003", "Serviço dupla (serviço conjugado)"] == "7000/7001/7002/7003"
    assert b.loc["41", "Juncao"] == "ok"                                # 41 numérico na SIGLA

def test_ambiguidade_menciona_servico_e_extra_sigla():
    sg, tt = _fontes()
    regs = v.normalizar(ds.juntar(sg, tt))
    occ = v.analisar(regs)
    amb = [o for o in occ if o["regra"] == "JUNCAO_AMBIGUA"][0]
    assert "20" in amb["mensagem"] and "Data" not in amb["mensagem"]
    assert next(r for r in regs if r["servico"] == "40")["extra"]       # "2 - Extra" na SIGLA

def test_juntar_filtra_data_e_sigla_com_data():
    sg, tt = _fontes()
    assert ds.juntar(sg, tt, "2026-10-15").empty
    sg2 = sg.copy(); sg2["Data"] = "14/10/2026"
    assert (ds.juntar(sg2, tt, "2026-10-14")["Juncao"] == "ok").sum() >= 1

def test_sigla_nao_usa_noshow_nem_planejada():
    sg, tt = _fontes()
    tt["No Show"] = 99
    sg["Planejada"] = "NÃO"
    occ = v.analisar(v.normalizar(ds.juntar(sg, tt)))
    assert not any("show" in o["mensagem"].lower() or "planejad" in o["mensagem"].lower() for o in occ)


if __name__ == "__main__":
    falhas = 0
    for nome, fn in sorted(globals().items()):
        if nome.startswith("test_") and callable(fn):
            try:
                fn(); print("ok   ", nome)
            except Exception as e:
                falhas += 1; print("FALHA", nome, "->", type(e).__name__, e)
    sys.exit(1 if falhas else 0)
