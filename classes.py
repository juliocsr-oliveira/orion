import re

NAO_SE_APLICA = "NÃO SE APLICA"

CLASSE_FROTA = {
    "CONVENCIONAL 44": ["CNV AR P44", "CONV C/AR", "EXEP44"],
    "EXECUTIVO 44": ["EXEP44", "EXEC44RJ", "CNV AR P44"],
    "EXECUTIVO 46": ["EXEP46", "EXEP46S10", "G8EXE46 E6", "G8EXEC46", "EXE7CP46", "P46", "EX46 E6", "EXEP46", 
                        "G7BA 1200", "G7BA 1350", "EXEP46 410"],
    "CONVENCIONAL 46": ["EXEP46", "EXEP46S10", "G8EXE46 E6", "G8EXEC46", "EXE7CP46", "P46", "EX46 E6", "EXEP46",
                         "G7BA 1200", "G7BA 1350", "EXEP46 410", "CNVSDI"],
    "SEMILEITO 42": ["BUSCO P42", "PLUS 1350", "PLUS G8 E6", "PLUS S10", "PLUS1350G8", "PLUS", "PLUS E6",
                     "PLUS EB", "PLUSG8", "AGUIAFLE42", "PLUSG8SP"],
    "CONVENCIONAL 42": ["BUSCO P42", "PLUS 1350", "PLUS G8 E6", "PLUS S10", "PLUS1350G8", "PLUS", "PLUS E6",
                        "PLUS EB", "PLUSG8", "AGUIAFLE42", "PLUSG8SP"],
    "DD LEITO 46": ["DD BUS L46", "DD L46", "DD46 E6", "DD46 E6", "DD46 E6", "DD L46", "DD46 G8"],
    "DD LEITO CAMA 54": ["DD54 E6", "DD54 E6", "DD54 E6", "DD54 G7", "DD54 G7", "DD54 G8",
                         "DD54 G8", "DD54 G7", "DD54 G8", "DDG7AGB 54", "DD AF 54"],
    "DD SEMILEITO 54": ["DD54 E6", "DD54 E6", "DD54 E6", "DD54 G7", "DD54 G7", "DD54 G8",
                         "DD54 G8", "DD54 G7", "DD54 G8", "DDG7AGB 54", "DD AF 54"],
    "DD CAMA INDIVIDUAL 54": ["DD54 E6", "DD54 E6", "DD54 E6", "DD54 G7", "DD54 G7", "DD54 G8",
                         "DD54 G8", "DD54 G7", "DD54 G8", "DDG7AGB 54", "DD AF 54"],
    "DD LEITO INDIVIDUAL 54": ["DD54 E6", "DD54 E6", "DD54 E6", "DD54 G7", "DD54 G7", "DD54 G8",
                             "DD54 G8", "DD54 G7", "DD54 G8", "DDG7AGB 54", "DD AF 54"],
    "DD SEMILEITO 64": ["DD BUS P64", "DD P64", "DD64 G8", "DD64 E6", "DD P64"],
    "DOUBLE 35": ["DOUBLE", "DOUBLE"],
    NAO_SE_APLICA: ["FICTICIOES", "CARR", "CARRB", "EXECP40", "FICTICIOBA"],
}

PODE, PODE_AST, NAO_PODE, SEM_REGRA = "PODE", "PODE*", "NÃO PODE", "SEM REGRA"
D64, D54, D46, DCI54, DLI54, D54_SEMI = "DD SEMILEITO 64", "DD LEITO CAMA 54", "DD LEITO 46", "DD CAMA INDIVIDUAL 54", "DD LEITO INDIVIDUAL 54", "DD SEMILEITO 54"
EXE46, SEMI42, CONV44, CONV42, CONV46, EXEC44, DBL35 = "EXECUTIVO 46", "SEMILEITO 42", "CONVENCIONAL 44","CONVENCIONAL 42", "CONVENCIONAL 46", "EXECUTIVO 44", "DOUBLE 35"
MATRIZ = {
    # EXECUTIVO 46 vendido
    EXE46: {
        D64: PODE,
        D54: PODE,
        D46: PODE,
        EXE46: PODE,
        CONV46: PODE,
        DBL35: NAO_PODE,
        SEMI42: PODE,
        CONV42: PODE,
        EXEC44: PODE,
    },

    # SEMILEITO 42 vendido (o veículo de 42 lugares é o mesmo SEMILEITO 42 / CONVENCIONAL 42: ver GRUPOS_EQUIVALENTES)
    SEMI42: {
        D64: PODE,
        D54: PODE,
        D46: PODE,
        EXE46: NAO_PODE,
        SEMI42: PODE,
        CONV42: PODE,
        CONV44: NAO_PODE,
        CONV46: NAO_PODE,
        DBL35: NAO_PODE,
    },

    # CONVENCIONAL 42 vendido: pode sair em qualquer veículo de 42 lugares (inclusive os cadastrados como SEMILEITO 42)
    # e, como o CONVENCIONAL 44, em classes superiores (menos lugares vendidos que o veículo comporta).
    CONV42: {
        D64: PODE,
        D54: PODE,
        D46: PODE,
        EXE46: PODE,
        EXEC44: PODE,
        SEMI42: PODE,
        CONV42: PODE,
        CONV44: PODE,
        CONV46: PODE,
        DBL35: NAO_PODE,
    },

    # CONVENCIONAL 44/46 vendido
    CONV44: {
        D64: PODE,
        D54: PODE,
        D46: PODE,
        EXE46: PODE,
        SEMI42: NAO_PODE,
        CONV42: NAO_PODE,
        CONV44: PODE,
        CONV46: PODE,
        EXEC44: PODE,
        DBL35: NAO_PODE,
    },

    CONV46: {
        D64: PODE,
        D54: PODE,
        D46: PODE,
        EXE46: PODE,
        CONV46: PODE,
        EXEC44: PODE,
        SEMI42: NAO_PODE,
        CONV42: NAO_PODE,
        CONV44: NAO_PODE,
        DBL35: NAO_PODE,
    },

    # DD SEMILEITO 64 vendido
    D64: {
        D64: PODE,
        D54: NAO_PODE,
        D46: NAO_PODE,
        EXE46: NAO_PODE,
        SEMI42: NAO_PODE,
        CONV42: NAO_PODE,
        CONV44: NAO_PODE,
        DBL35: NAO_PODE,
    },

    # DD LEITO 46 vendido
    D46: {
        D64: NAO_PODE,
        D54: NAO_PODE,
        D46: PODE,
        EXE46: NAO_PODE,
        SEMI42: NAO_PODE,
        CONV42: NAO_PODE,
        CONV44: NAO_PODE,
        DBL35: NAO_PODE,
    },

    # DD LEITO CAMA 54 vendido
    D54: {
        D64: NAO_PODE,
        D54: PODE,
        D46: NAO_PODE,
        EXE46: NAO_PODE,
        SEMI42: NAO_PODE,
        CONV42: NAO_PODE,
        CONV44: NAO_PODE,
        DBL35: NAO_PODE,
        DCI54: PODE,
        DLI54: PODE,
        D54_SEMI: PODE,
    },

    # DOUBLE 35 vendido
    DBL35: {
        D64: NAO_PODE,
        D54: NAO_PODE,
        D46: PODE,
        EXE46: NAO_PODE,
        SEMI42: NAO_PODE,
        CONV42: NAO_PODE,
        CONV44: NAO_PODE,
        DBL35: PODE,
    },
}

for _c in (DCI54, DLI54, D54_SEMI):
    MATRIZ[_c] = dict(MATRIZ[D54])

COLUNAS_MATRIZ = {D64, D54, D46, DCI54, DLI54, D54_SEMI, EXE46, SEMI42, CONV42, CONV44, CONV46, EXEC44, DBL35}

SINONIMOS = {"ddp64": D64, "ddp54": D54, "ddp46": D46, "convencional4446": CONV44, "convencional44ou46": CONV44}

DESCRICAO_TTBS = {
    "executivo": {EXE46}, "executivoaguiaflex": {EXE46},
    "semileito": {SEMI42}, "semileitoaguiaflex": {SEMI42},
    # CONVENCIONAL é ambíguo (44/46 ou 42): a frota escalada decide (veículo de 42 lugares -> CONVENCIONAL 42)
    "convencional": {CONV46, CONV44, CONV42,}, "convcar": {CONV46, CONV44, CONV42}, "convencionalcar": {CONV46, CONV44, CONV42,},
    "caracturbanacar": {CONV46,CONV44, CONV42, CONV46,}, "convencionalaguiaflex": {CONV46,CONV44, CONV42,},
    "ddsemileito": {D64}, "ddsemileitoaguiaflex": {D64},
    "ddleitocama": {D54}, "ddleitocamaaguiaflex": {D54},
    "ddcamaindividual": {DCI54},
    "ddleito": {D46, D54}, "ddleitoindividual": {D46, D54, DLI54},      # DD LEITO: 46 ou 54 (5.4)
    "leito": {D46, D54},
    "doubleleito": {DBL35}, "doublesemileito": {DBL35},
}


def _k(s) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


_PADROES = {c: [_k(p) for p in ps] for c, ps in CLASSE_FROTA.items()}
_CANON = {_k(c): c for c in CLASSE_FROTA}
_GRUPOS_EQ = None      # preenchido logo após a definição de _grupos_equivalentes()


def classes_vendidas(texto) -> set:
    """Classe(s) da matriz para a descrição vendida no Totalbus. Vazio = não reconhecida."""
    if texto is None or str(texto).strip() == "":
        return set()
    k = _k(re.sub(r"lugares?", "", str(texto), flags=re.I))
    if k in _CANON:
        return {_CANON[k]}
    if k in SINONIMOS:
        return {SINONIMOS[k]}
    return set(DESCRICAO_TTBS.get(k, ()))


def normalizar_classe(texto):
    """Classe única da descrição, ou None se não reconhecida ou ambígua (ex.: DD LEITO)."""
    c = classes_vendidas(texto)
    return next(iter(c)) if len(c) == 1 else None


SUFIXOS_UF = ("es", "ba", "sp", "rj")


def _k_frota(frota) -> str:
    """Chave auxiliar da frota para comparação: remove o sufixo estadual (ES/BA/SP/RJ) no FIM do texto.
    Só é usada na comparação; o texto original da frota e os padrões cadastrados não são alterados."""
    texto = re.sub(r"\s+(ES|BA|SP|RJ)\s*$", "", str(frota).strip(), flags=re.I)
    return _k(texto)


def classes_da_frota(frota) -> set:
    """Todas as classes cujo padrão casa com a frota (a mesma frota pode casar com mais de uma classe:
    DD54 casa com as três classes DD 54, por cadastro intencional)."""
    if not frota or not str(frota).strip():
        return set()
    ks = {_k(frota), _k_frota(frota)}
    return {c for c, ps in _PADROES.items() if any(p in k for p in ps for k in ks if k)}


def capacidade_da_classe(classe):
    """Capacidade derivada do número final da classe (DOUBLE 35 = 35). NÃO SE APLICA não tem capacidade."""
    if not classe or classe == NAO_SE_APLICA:
        return None
    m = re.search(r"(\d+)$", classe)
    return int(m.group(1)) if m else None

_GRAVIDADE = {PODE: 0, PODE_AST: 1, SEM_REGRA: 2, NAO_PODE: 3}


def combinar_resultados(pares) -> str:
    return max(pares, key=lambda r: _GRAVIDADE[r]) if pares else SEM_REGRA


def _grupos_equivalentes():
    por_padrao = {}
    for c, ps in _PADROES.items():
        por_padrao.setdefault(tuple(sorted(set(ps))), []).append(c)
    return [set(g) for g in por_padrao.values()]


def _resultado_veiculo(vendida, escaladas) -> str:
    """Resultado da classe vendida contra TODAS as classes que a frota casa (ver nota acima)."""
    linha = MATRIZ.get(vendida, {})
    por_grupo = []
    for g in _GRUPOS_EQ:
        cols = [e for e in escaladas if e in g and e in COLUNAS_MATRIZ]
        if not cols:
            continue
        definidos = [linha[e] for e in cols if e in linha]          # coluna sem regra não "vota" dentro do grupo
        por_grupo.append(min(definidos, key=lambda r: _GRAVIDADE[r]) if definidos else SEM_REGRA)
    return combinar_resultados(por_grupo)


def avaliar(classe_ttbs, frota) -> dict:
    """Compara a Classe (TTBS) com a classe deduzida da Frota (SIGLA) pela MATRIZ.
    resultado: PODE | PODE* | NÃO PODE | SEM REGRA | N/A (frota 'não se aplica') | None (faltam dados / não reconhecido)."""
    vend, esc = classes_vendidas(classe_ttbs), classes_da_frota(frota)
    out = {"escalada": " / ".join(sorted(esc)) or None, "escalada_classes": sorted(esc),
           "vendida": " / ".join(sorted(vend)) or None, "resultado": None}
    if not vend or not esc:
        return out
    if len(vend) > 1 and vend & esc:          # descrição ambígua (DD LEITO): a frota decide 46 ou 54
        vend = vend & esc
        out["vendida"] = " / ".join(sorted(vend))
    if vend == {NAO_SE_APLICA} or esc == {NAO_SE_APLICA}:
        out["resultado"] = "N/A"
        return out
    out["resultado"] = combinar_resultados([_resultado_veiculo(v, esc) for v in vend])
    return out


FAMILIA_DD, FAMILIA_DOUBLE = "DD", "DOUBLE"

_COMPONENTE_DD = {
    "camaindividual", "cama", "camacv", "leitoindividual",     # confirmado: pedaços de veículo DD
    "ddleitocama", "ddleitocamaaguiaflex",
    "ddsemileito", "ddsemileitoaguiaflex",
    "ddconvencional", "ddconvencionalaguiaflex",
    "ddleito", "ddleitoindividual",
}
_COMPONENTE_DOUBLE = {"doubleleito", "doublesemileito", "convencional"}
# Papel de cada serviço comercial dentro de um veículo DD54 (cadastros DD 54 existentes).
_PAPEL_DD54 = {
    "camaindividual": "DD CAMA INDIVIDUAL 54", "cama": "DD CAMA INDIVIDUAL 54",
    "camacv": "DD CAMA INDIVIDUAL 54",
    "leitoindividual": "DD LEITO INDIVIDUAL 54", "ddleitoindividual": "DD LEITO INDIVIDUAL 54",
    "ddleitocama": "DD LEITO CAMA 54", "ddleitocamaaguiaflex": "DD LEITO CAMA 54",
    "ddsemileito": "DD SEMILEITO 54", "ddsemileitoaguiaflex": "DD SEMILEITO 54",
    "ddconvencional": "DD SEMILEITO 54", "ddconvencionalaguiaflex": "DD SEMILEITO 54",
}


def _k_desc(texto) -> str:
    return _k(re.sub(r"lugares?", "", str(texto), flags=re.I)) if texto else ""


def familia_da_descricao(texto):
    """Família do veículo de que a descrição comercial pode ser pedaço (DD, DOUBLE) ou None."""
    k = _k_desc(texto)
    return FAMILIA_DD if k in _COMPONENTE_DD else FAMILIA_DOUBLE if k in _COMPONENTE_DOUBLE else None


def familia_da_classe(classe):
    """Família de uma classe escalada (DD 46/54/64 -> DD; DOUBLE 35 -> DOUBLE) ou None."""
    c = str(classe or "")
    return FAMILIA_DD if c.startswith("DD") else FAMILIA_DOUBLE if c.startswith("DOUBLE") else None


def eh_componente_multi(texto) -> bool:
    """A descrição comercial pode ser um pedaço de um veículo DD/DOUBLE (só tem sentido dentro de um grupo)."""
    return familia_da_descricao(texto) is not None


def eh_classe_multi(classe) -> bool:
    return familia_da_classe(classe) is not None


def classe_no_grupo(texto, classes_veiculo):
    """Classe escalada que corresponde a este serviço dentro de um grupo, quando o veículo é DD54.
    Nos demais veículos (DD 46/64, DOUBLE 35) há uma única classe e ela é devolvida. None se não for possível afirmar."""
    multi = sorted(c for c in (classes_veiculo or ()) if eh_classe_multi(c))
    if len(multi) == 1:
        return multi[0]
    papel = _PAPEL_DD54.get(_k_desc(texto))
    return papel if papel in multi else None


_GRUPOS_EQ = _grupos_equivalentes()
