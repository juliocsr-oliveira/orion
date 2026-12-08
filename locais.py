import csv, pathlib, re, unicodedata

_ARQ = pathlib.Path(__file__).parent / "locais.csv"
LOCAIS: dict[str, str] = {}
if _ARQ.exists():
    with open(_ARQ, encoding="utf-8-sig", newline="") as f:
        for linha in csv.reader(f, delimiter=";"):
            if len(linha) >= 2 and linha[0].strip().lower() != "codigo":
                LOCAIS[linha[0].strip().upper()] = linha[1].strip()


def nome_local(valor):
    """'VIX' -> 'VITORIA - ES'. Se não for um código conhecido, devolve o texto original."""
    if valor is None or str(valor).strip() == "":
        return None
    s = str(valor).strip()
    return LOCAIS.get(s.upper(), s)


def eh_vitoria(nome) -> bool:
    """True só para a cidade de Vitória/ES (não casa com 'Vitória da Conquista')."""
    if not nome:
        return False
    s = unicodedata.normalize("NFKD", str(nome)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z]", "", s) == "vitoriaes"
