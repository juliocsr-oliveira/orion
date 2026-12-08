import os
import pathlib
import re
import time
import unicodedata
from datetime import date, timedelta

import pandas as pd

BASE = pathlib.Path(__file__).parent


def _inteiro_env(nome, padrao):
    try:
        return int(os.getenv(nome, padrao))
    except ValueError:
        return padrao


DIAS_INICIO = _inteiro_env("DIAS_INICIO", 0)     
DIAS_FIM = _inteiro_env("DIAS_FIM", 5)            


def janela_datas(hoje=None, ini=None, fim=None) -> list[str]:
    """Datas D+ini .. D+fim (ISO). Hoje dia 25 com D+1..D+5 -> 26, 27, 28, 29 e 30."""
    hoje = hoje or date.today()
    ini = DIAS_INICIO if ini is None else ini
    fim = DIAS_FIM if fim is None else fim
    return [(hoje + timedelta(days=n)).isoformat() for n in range(ini, fim + 1)]

COLUNAS_SAIDA = [
    "Serviço", "Serviço dupla (serviço conjugado)", "Data", "Horário", "Origem", "Destino", "Classe (TTBS)",
    "Capacidade TTBS", "Tipo", "Plataforma", "Tipo Serviço", "Linha", "Frota SIGLA",
    "Situação SIGLA", "Planejada", "NoShow", "Juncao", "Linha Planilha",
]


def _normalizar_nome(valor):
    texto = unicodedata.normalize("NFKD", str(valor))
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]", "", texto.lower())


def _normalizar_servico(valor):
    """Padroniza o serviço: 0167, '0167' e 167.0 passam a ser '167'."""
    if valor is None or (not isinstance(valor, str) and pd.isna(valor)):
        return None
    texto = str(valor).strip()
    if not texto:
        return None
    if re.fullmatch(r"\d+\.0+", texto):
        texto = texto.split(".")[0]
    if texto.isdigit():
        texto = str(int(texto))
    return re.sub(r"\s+", " ", texto.upper())


def _data_iso(valor):
    if valor is None or (not isinstance(valor, str) and pd.isna(valor)):
        return None
    if hasattr(valor, "strftime"):
        return valor.strftime("%Y-%m-%d")
    s = str(valor).strip()[:10]
    for f in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return pd.to_datetime(s, format=f).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return None


_ALIASES = {
    "servico": "servico", "serviconumero": "servico",
    "servicodupla": "dupla", "servicoconjugado": "dupla",
    "frota": "frota", "frotasigla": "frota",
    "situacao": "situacao_sigla", "situacaosigla": "situacao_sigla",
    "tiposervico": "tipo_servico", "planejada": "planejada",
    "data": "data", "linha": "linha", "horario": "horario",
    "origem": "origem", "destino": "destino",
    "classe": "classe", "classettbs": "classe",
    "capacidade": "capacidade", "capacidadettbs": "capacidade",
    "noshow": "noshow", "plataforma": "plataforma", "tipo": "tipo",
}


def _padronizar_colunas(df):
    """Converte cabeçalhos conhecidos para nomes internos. Colunas não reconhecidas são ignoradas."""
    renomear = {}
    for coluna in df.columns:
        destino = _ALIASES.get(_normalizar_nome(coluna))
        if destino and destino not in renomear.values():
            renomear[coluna] = destino
    return df.rename(columns=renomear)


def _preparar(df, origem):
    df = _padronizar_colunas(df.copy())
    if "servico" not in df.columns:
        raise ValueError(f"A fonte {origem} não possui a coluna SERVIÇO.")
    return df


def _reparar_truncado(partes: list[str]) -> list[str]:
    """A exportação da SIGLA corta o campo Serviço em ~17 caracteres ("1244/1245/1246/12").
    Se o último trecho é um prefixo do número seguinte da sequência (12 -> 1247), ele é recuperado;
    se não for possível confirmar, o trecho truncado é descartado (nunca vira um serviço falso)."""
    if len(partes) < 2 or "/".join(partes).__len__() < 16:
        return partes
    ant, ult = partes[-2], partes[-1]
    if ant.isdigit() and ult.isdigit() and len(ult) < len(ant):
        prox = str(int(ant) + 1).zfill(len(ant))
        return partes[:-1] + [prox] if prox.startswith(ult) else partes[:-1]
    return partes


def _desmembrar_servicos_sigla(df):
    """"4243/4244/4245" vira 3 registros (um por serviço) preservando o texto original."""
    df = df.copy()
    df["servico_sigla_original"] = df["servico"].map(lambda v: None if pd.isna(v) else str(v).strip())
    df["_lista"] = df["servico"].map(
        lambda v: [] if pd.isna(v) else _reparar_truncado([p for p in re.split(r"\s*/\s*", str(v).strip()) if p]))
    # identificador da operação conjugada já com o trecho truncado reparado (ex.: "1244/1245/1246/1247")
    df["_conj"] = df["_lista"].map(lambda l: "/".join(l) if len(l) > 1 else None)
    df = df.explode("_lista").dropna(subset=["_lista"]).copy()
    df["servico"] = df["_lista"]
    df["_servico_chave"] = df["servico"].map(_normalizar_servico)
    return df.drop(columns="_lista")


def _colapsar_sigla(s):
    """Uma linha de SIGLA por serviço quando as linhas são equivalentes para a auditoria.

    Linhas repetidas do mesmo serviço (trechos, ou a mesma escala exportada duas vezes) só geram ambiguidade
    quando divergem no que a auditoria usa: frota, tipo de serviço ou conjugação.
    Retorna (df_unico, chaves_ambiguas, dupla_comum_das_ambiguas).
    """
    cols = ["_servico_chave", "_data_chave", "frota", "tipo_servico", "_conj"]
    s = s.copy()
    for c in cols:
        if c not in s.columns:
            s[c] = None
    s["_data_chave"] = s["_data_chave"].fillna("")
    import classes as cl      # frotas que só diferem por ruído de texto (ex.: "DD54 E6 BA   1487") são equivalentes

    def _f(v):
        if pd.isna(v):
            return None
        classes = cl.classes_da_frota(v)
        return "|".join(sorted(classes)) if classes else str(v).strip()
    s["_f"] = s["frota"].map(_f)
    s["_t"] = s["tipo_servico"].map(lambda v: None if pd.isna(v) else str(v).strip())
    s["_c"] = s["_conj"].where(s["_conj"].notna(), None)
    dist = s.drop_duplicates(["_servico_chave", "_data_chave", "_f", "_t", "_c"], keep="first")
    k = ["_servico_chave", "_data_chave"]
    contagem = dist.groupby(k).size()
    amb = set(contagem[contagem > 1].index)
    unico = dist[~pd.MultiIndex.from_frame(dist[k]).isin(amb)].copy()
    # conjugação comum às linhas ambíguas (se todas concordam, não perde o reconhecimento do veículo físico)
    comum = {}
    for chave in amb:
        grupo = dist[(dist["_servico_chave"] == chave[0]) & (dist["_data_chave"] == chave[1])]
        valores = {v for v in grupo["_c"] if v}
        comum[chave] = next(iter(valores)) if len(valores) == 1 and grupo["_c"].notna().all() else None
    return unico, amb, comum


def juntar(sigla: pd.DataFrame, ttbs: pd.DataFrame, data: str | None = None) -> pd.DataFrame:
    """Relaciona SIGLA e Totalbus pelo identificador do serviço e devolve a base dos serviços comercializados."""
    s = _desmembrar_servicos_sigla(_preparar(sigla, "SIGLA"))
    t = _preparar(ttbs, "Totalbus").reset_index(drop=True)
    t["_linha_planilha"] = t.index + 2
    t["_data_iso"] = t["data"].map(_data_iso) if "data" in t.columns else None
    if data and "data" in t.columns:
        t = t[t["_data_iso"] == data].copy()

    t["_servico_chave"] = t["servico"].map(_normalizar_servico)
    # Sem coluna de data na SIGLA, o cruzamento é só pelo serviço (chave de data vazia nos dois lados).
    com_data_sigla = "data" in s.columns and s["data"].map(_data_iso).notna().any()
    s["_data_chave"] = s["data"].map(_data_iso).fillna("") if com_data_sigla else ""
    t["_data_chave"] = t["_data_iso"].fillna("") if com_data_sigla else ""

    sigla_unica, amb_sigla, comum_amb = _colapsar_sigla(s)
    k = ["_servico_chave", "_data_chave"]
    dup_t = t.duplicated(k, keep=False) & t["_servico_chave"].notna()

    s_idx = sigla_unica.set_index(k)
    s_idx = s_idx[~s_idx.index.duplicated(keep="first")]
    linhas = []
    for pos, row in t.iterrows():
        chave = (row["_servico_chave"], row["_data_chave"])
        reg = {c: None for c in COLUNAS_SAIDA}
        reg.update({
            "Serviço": row.get("servico"), "Data": row.get("data"), "Horário": row.get("horario"),
            "Origem": row.get("origem"), "Destino": row.get("destino"), "Classe (TTBS)": row.get("classe"),
            "Capacidade TTBS": row.get("capacidade"), "Tipo": row.get("tipo"),
            "Plataforma": row.get("plataforma"), "NoShow": row.get("noshow"), "Linha": row.get("linha"),
            "Linha Planilha": row["_linha_planilha"],
        })
        # Totalbus repetido para o mesmo serviço: não associa automaticamente
        amb_sig = chave in amb_sigla
        if dup_t[pos] or amb_sig:
            reg["Juncao"] = "ambigua"
            if amb_sig:
                reg["Serviço dupla (serviço conjugado)"] = comum_amb.get(chave)
        elif chave in s_idx.index:
            lin = s_idx.loc[chave]
            reg["Juncao"] = "ok"
            reg["Serviço dupla (serviço conjugado)"] = lin.get("_conj")
            reg["Frota SIGLA"] = lin.get("frota")
            reg["Tipo Serviço"] = lin.get("tipo_servico")           # SIGLA
            reg["Situação SIGLA"] = lin.get("situacao_sigla")
            reg["Planejada"] = lin.get("planejada")
            if "linha" in lin.index and not pd.isna(lin.get("linha")):
                reg["Linha"] = lin.get("linha")                       # Linha: fonte SIGLA
        else:
            reg["Juncao"] = "sem_correspondencia"
        linhas.append(reg)
    return pd.DataFrame(linhas, columns=COLUNAS_SAIDA)


def estatisticas_cruzamento(sigla: pd.DataFrame, ttbs: pd.DataFrame, data: str | None = None) -> dict:
    """Quantos serviços da SIGLA não têm venda no Totalbus (reservas, turismo, etc.) — só informativo."""
    s = _desmembrar_servicos_sigla(_preparar(sigla, "SIGLA"))
    t = _preparar(ttbs, "Totalbus")
    if data and "data" in s.columns and s["data"].map(_data_iso).notna().any():
        s = s[s["data"].map(_data_iso) == data]
    if data and "data" in t.columns:
        t = t[t["data"].map(_data_iso) == data]
    ts = set(t["servico"].map(_normalizar_servico).dropna())
    return {"sigla_sem_venda": int(len(set(s["_servico_chave"].dropna()) - ts))}


def datas_do_totalbus(ttbs: pd.DataFrame) -> list[str]:
    t = _padronizar_colunas(ttbs.copy())
    if "data" not in t.columns:
        return []
    return sorted({d for d in t["data"].map(_data_iso) if d})


class ExcelSource:
    """Lê duas planilhas independentes e entrega a base consolidada."""

    def __init__(self, caminho_sigla: str, caminho_totalbus: str, aba_sigla=0, aba_totalbus=0):
        self.caminho_sigla, self.caminho_totalbus = caminho_sigla, caminho_totalbus
        self.aba_sigla, self.aba_totalbus = aba_sigla, aba_totalbus
        self._cache = None
        self.avisos: list[str] = []

    def mensagem_vazio(self):
        return None

    def _ler(self):
        arqs = (self.caminho_sigla, self.caminho_totalbus)
        for caminho, nome in zip(arqs, ("SIGLA", "Totalbus")):
            if not os.path.exists(caminho):
                raise FileNotFoundError(f"Arquivo da fonte {nome} não encontrado: {caminho}")
        assinatura = tuple((c, os.path.getmtime(c)) for c in arqs)
        if not self._cache or self._cache[0] != assinatura:      # relê só se a planilha mudou
            sig = pd.read_excel(self.caminho_sigla, sheet_name=self.aba_sigla, dtype=object)
            ttb = pd.read_excel(self.caminho_totalbus, sheet_name=self.aba_totalbus, dtype=object)
            self._cache = (assinatura, sig, ttb)
        return self._cache[1], self._cache[2]

    def datas(self) -> list[str]:
        return datas_do_totalbus(self._ler()[1])

    def carregar(self, data: str | None = None) -> pd.DataFrame:
        sig, ttb = self._ler()
        return juntar(sig, ttb, data)

    def extras(self, data: str | None = None) -> dict:
        sig, ttb = self._ler()
        return estatisticas_cruzamento(sig, ttb, data)


_EXTENSOES = (".xlsx", ".xlsm", ".xls", ".csv")
_NOME_REL = re.compile(r"^(sigla|totalbus)(.*)$", re.I)
_OFFSET = re.compile(r"d\s*\+?\s*(\d)")


def _ler_arquivo(caminho: pathlib.Path) -> pd.DataFrame:
    if caminho.suffix.lower() == ".csv":
        for enc in ("utf-8-sig", "latin-1"):
            try:
                return pd.read_csv(caminho, sep=None, engine="python", dtype=object, encoding=enc)
            except UnicodeDecodeError:
                continue
    return pd.read_excel(caminho, sheet_name=0, dtype=object)


class PastaSource:
    """Lê os relatórios da pasta (siglad1..d5 / totalbusd1..d5) e entrega só a janela D+1..D+5.

    A data de cada linha é a da coluna DATA do relatório; o sufixo dN do nome só entra quando o arquivo não tem
    data. Se um mesmo dia aparecer em mais de um arquivo, vale o arquivo mais recente (sem duplicar serviços)."""

    def __init__(self, pasta=None, hoje=None, ini=None, fim=None):
        self.pasta = pathlib.Path(pasta or os.getenv("RELATORIOS_DIR") or BASE / "relatorios")
        self._hoje, self.ini, self.fim = hoje, ini, fim
        self._cache = None
        self._avisos_base: list[str] = []
        self.avisos: list[str] = []

    # --- janela ---
    @property
    def hoje(self) -> date:
        return self._hoje or date.today()

    def janela(self) -> list[str]:
        return janela_datas(self.hoje, self.ini, self.fim)

    # --- descoberta e leitura ---
    def _arquivos(self):
        if not self.pasta.is_dir():
            raise FileNotFoundError(f"Pasta de relatórios não encontrada: {self.pasta}")
        achados = {"sigla": [], "totalbus": []}
        for arq in sorted(self.pasta.iterdir()):
            if not arq.is_file() or arq.name.startswith(("~$", ".")) or arq.suffix.lower() not in _EXTENSOES:
                continue
            m = _NOME_REL.match(arq.stem.strip())
            if not m:
                continue
            off = _OFFSET.search(m.group(2).lower())
            achados[m.group(1).lower()].append((arq, int(off.group(1)) if off else None))
        return achados

    def _datar(self, df, offset, nome, avisos):
        """Garante a coluna de data: usa a do relatório e, se faltar, o D+n do nome do arquivo."""
        esperado = (self.hoje + timedelta(days=offset)).isoformat() if offset is not None else None
        col = next((c for c in df.columns if _normalizar_nome(c) == "data"), None)
        if col is not None:
            datas = df[col].map(_data_iso)
            if esperado and datas.notna().any() and set(datas.dropna()) != {esperado}:
                avisos.append(f"{nome}: o nome indica D+{offset} ({esperado}), mas a coluna Data traz "
                              f"{', '.join(sorted(set(datas.dropna())))}. Usando a coluna Data.")
            if esperado:
                datas = datas.fillna(esperado)
            elif datas.isna().any():
                avisos.append(f"{nome}: há linhas sem data e o nome não traz D+n.")
        elif esperado:
            datas = pd.Series(esperado, index=df.index)
        else:
            avisos.append(f"{nome}: sem coluna Data e sem D+n no nome; o arquivo foi ignorado.")
            return None
        out = df.copy()
        if col is not None:
            out = out.drop(columns=[col])
        out.insert(0, "Data", datas.values)
        return out

    def _ler(self):
        achados = self._arquivos()
        assinatura = tuple((str(a), a.stat().st_mtime, a.stat().st_size) for k in achados for a, _ in achados[k])
        if self._cache and self._cache[0] == assinatura:
            return self._cache[1], self._cache[2]
        avisos, tabelas = [], {}
        for tipo, lista in achados.items():
            por_data = {}                                   # data -> (mtime, nome, df)
            for arq, off in lista:
                try:
                    df = _ler_arquivo(arq)
                except ImportError:
                    avisos.append(f"{arq.name}: formato .xls exige o pacote xlrd (ou salve como .xlsx).")
                    continue
                except Exception as erro:                   # arquivo aberto/corrompido: avisa e segue com os demais
                    avisos.append(f"{arq.name}: não foi possível ler ({erro}).")
                    continue
                df = self._datar(df, off, arq.name, avisos)
                if df is None:
                    continue
                for dia, bloco in df.groupby("Data", sort=True):
                    atual = por_data.get(dia)
                    chave = (arq.stat().st_mtime, arq.name)
                    if atual is None or chave > atual[0]:
                        por_data[dia] = (chave, arq.name, bloco)
            tabelas[tipo] = pd.concat([b for _, _, b in por_data.values()], ignore_index=True) if por_data else None
            if por_data:
                self._avisar_duplicados(tipo, lista, por_data, avisos)
        if tabelas["totalbus"] is None:
            raise FileNotFoundError(f"Nenhum relatório do Totalbus (totalbusd1 ... totalbusd5) encontrado em {self.pasta}.")
        if tabelas["sigla"] is None:
            raise FileNotFoundError(f"Nenhum relatório da SIGLA (siglad1 ... siglad5) encontrado em {self.pasta}.")
        self._avisos_base = avisos
        self.avisos = list(avisos)
        self._cache = (assinatura, tabelas["sigla"], tabelas["totalbus"])
        return self._cache[1], self._cache[2]

    @staticmethod
    def _avisar_duplicados(tipo, lista, por_data, avisos):
        usados = {nome for _, nome, _ in por_data.values()}
        for arq, _ in lista:
            if arq.name not in usados:
                avisos.append(f"{arq.name}: todos os dias deste arquivo também estão em arquivo mais recente de {tipo}; ignorado.")

    # --- interface comum ---
    def datas(self) -> list[str]:
        _, ttb = self._ler()
        no_arquivo = set(datas_do_totalbus(ttb))
        datas = [d for d in self.janela() if d in no_arquivo]
        sig, _ = self._ler()
        com_sigla = {d for d in (sig["Data"].map(_data_iso) if "Data" in sig.columns else []) if d}
        self.avisos = list(self._avisos_base)
        for d in datas:
            if d not in com_sigla:
                self.avisos.append(f"Há vendas no Totalbus para {d}, mas nenhum relatório da SIGLA traz essa data.")
        return datas

    def mensagem_vazio(self):
        try:
            _, ttb = self._ler()
        except FileNotFoundError as erro:
            return str(erro)
        j = self.janela()
        achadas = datas_do_totalbus(ttb)
        return (f"Nenhum relatório na janela D+{self.ini if self.ini is not None else DIAS_INICIO} a "
                f"D+{self.fim if self.fim is not None else DIAS_FIM} ({j[0]} a {j[-1]}). "
                f"Datas encontradas em {self.pasta.name}/: {', '.join(achadas) or 'nenhuma'}.")

    def carregar(self, data: str | None = None) -> pd.DataFrame:
        sig, ttb = self._ler()
        return juntar(sig, ttb, data)

    def extras(self, data: str | None = None) -> dict:
        sig, ttb = self._ler()
        return estatisticas_cruzamento(sig, ttb, data)


class BancoSource:
    """Lê SIGLA e Totalbus via SQL (sql/sigla.sql e sql/totalbus.sql) e usa a mesma integração.
    Sempre busca a janela D+1..D+5 (:data_ini e :data_fim); com DATA_ANALISE definido, só esse dia."""

    TTL = 60      # segundos: o banco é consultado uma vez por minuto, não a cada clique

    def __init__(self, url_sigla: str, url_totalbus: str, data: str | None = None, hoje=None, ini=None, fim=None):
        self.url_sigla, self.url_totalbus, self.data = url_sigla, url_totalbus, data
        self._hoje, self.ini, self.fim = hoje, ini, fim
        self._cache = None
        self.avisos: list[str] = []

    @classmethod
    def from_env(cls):
        return cls(os.environ["SIGLA_DB_URL"], os.environ["TOTALBUS_DB_URL"], os.getenv("DATA_ANALISE") or None)

    def mensagem_vazio(self):
        return None

    def janela(self) -> list[str]:
        if self.data:
            return [self.data]
        return janela_datas(self._hoje, self.ini, self.fim)

    def _ler(self, url: str, arquivo: str, params: dict) -> pd.DataFrame:
        from sqlalchemy import create_engine, text
        with create_engine(url).connect() as con:
            return pd.read_sql(text((BASE / "sql" / arquivo).read_text(encoding="utf-8")), con, params=params)

    def _dados(self):
        j = self.janela()
        params = {"data_ini": j[0], "data_fim": j[-1]}
        if self._cache and self._cache[0] == params and time.time() - self._cache[1] < self.TTL:
            return self._cache[2], self._cache[3]
        sig = self._ler(self.url_sigla, "sigla.sql", params)
        ttb = self._ler(self.url_totalbus, "totalbus.sql", params)
        self._cache = (params, time.time(), sig, ttb)
        return sig, ttb

    def datas(self) -> list[str]:
        return self.janela()

    def carregar(self, data: str | None = None) -> pd.DataFrame:
        sig, ttb = self._dados()
        return juntar(sig, ttb, data)

    def extras(self, data: str | None = None) -> dict:
        sig, ttb = self._dados()
        return estatisticas_cruzamento(sig, ttb, data)
