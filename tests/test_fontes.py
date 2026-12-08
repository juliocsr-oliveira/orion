"""Testes da leitura dos relatórios (pasta relatorios, janela D+1..D+5) e do modo banco."""
import os, sys, pathlib, tempfile, time
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
from datetime import date
import pandas as pd
import analise, data_source as ds

HOJE = date(2026, 11, 25)


def ttbs(dia, servicos=("100",), classe="EXECUTIVO", cap=46):
    return pd.DataFrame({"Data": [pd.Timestamp(dia)] * len(servicos), "Serviço": list(servicos), "Horário": ["10:00"] * len(servicos),
                         "Origem": ["VITORIA - ES"] * len(servicos), "Destino": ["RIO DE JANEIRO - RJ"] * len(servicos),
                         "Classe": [classe] * len(servicos), "Capacidade": [cap] * len(servicos),
                         "Tipo": ["REGULAR"] * len(servicos), "Plataforma": [21] * len(servicos)})


def sigla(dia, servicos=("100",), frota="EXEP46", com_data=True):
    d = {"Serviço": list(servicos), "Frota": [frota] * len(servicos), "Tipo Serviço": ["0 - Normal"] * len(servicos),
         "Linha": ["1"] * len(servicos)}
    if com_data:
        d = {"Data": [pd.Timestamp(dia)] * len(servicos), **d}
    return pd.DataFrame(d)


def pasta(**arquivos):
    tmp = pathlib.Path(tempfile.mkdtemp())
    for nome, df in arquivos.items():
        df.to_excel(tmp / f"{nome}.xlsx", index=False)
    return tmp


def test_janela_d_mais_5():
    assert ds.janela_datas(HOJE, 1, 5) == ["2026-11-26", "2026-11-27", "2026-11-28", "2026-11-29", "2026-11-30"]
    assert ds.janela_datas(date(2026, 11, 28), 1, 5)[-1] == "2026-12-03"            # vira o mês
    assert ds.janela_datas(HOJE, 0, 1) == ["2026-11-25", "2026-11-26"]


def test_pasta_le_arquivos_por_nome_e_mostra_so_d1_a_d5():
    p = pasta(siglad1=sigla("2026-11-26"), totalbusd1=ttbs("2026-11-26"),
              siglad2=sigla("2026-11-27"), totalbusd2=ttbs("2026-11-27"),
              sigla=sigla("2026-11-25"), totalbus=ttbs("2026-11-25"),            # hoje: fora da janela
              siglad9=sigla("2026-12-04"), totalbusd9=ttbs("2026-12-04"))        # além de D+5: fora
    src = ds.PastaSource(p, hoje=HOJE)
    assert src.datas() == ["2026-11-26", "2026-11-27"] and src.avisos == []
    base = src.carregar("2026-11-26")
    assert len(base) == 1 and base["Juncao"].tolist() == ["ok"] and base["Frota SIGLA"].tolist() == ["EXEP46"]


def test_pasta_data_do_relatorio_vale_mais_que_o_nome():
    p = pasta(siglad3=sigla("2026-11-27"), totalbusd3=ttbs("2026-11-27"))           # nome diz D+3 (28), dados dizem 27
    src = ds.PastaSource(p, hoje=HOJE)
    assert src.datas() == ["2026-11-27"]
    assert any("totalbusd3.xlsx" in a and "coluna Data" in a for a in src.avisos)


def test_pasta_sem_coluna_data_usa_o_d_n_do_nome():
    p = pasta(siglad2=sigla("x", com_data=False), totalbusd2=ttbs("2026-11-27").drop(columns="Data"))
    src = ds.PastaSource(p, hoje=HOJE)
    assert src.datas() == ["2026-11-27"]
    assert src.carregar("2026-11-27")["Juncao"].tolist() == ["ok"]


def test_pasta_mesmo_dia_em_dois_arquivos_vale_o_mais_recente():
    p = pasta(siglad1=sigla("2026-11-26"), totalbusd1=ttbs("2026-11-26", ("100", "101")))
    novo = pd.DataFrame(ttbs("2026-11-26", ("100", "101", "102")))
    novo.to_excel(p / "totalbusd5.xlsx", index=False)
    os.utime(p / "totalbusd1.xlsx", (time.time() - 100, time.time() - 100))         # d1 é o mais antigo
    src = ds.PastaSource(p, hoje=HOJE)
    base = src.carregar("2026-11-26")
    assert sorted(base["Serviço"].astype(str)) == ["100", "101", "102"]             # sem duplicar nem ambiguidade
    assert (base["Juncao"] != "ambigua").all()


def test_pasta_vazia_na_janela_e_mensagem():
    p = pasta(sigla=sigla("2026-11-25"), totalbus=ttbs("2026-11-25"))
    src = ds.PastaSource(p, hoje=HOJE)
    assert src.datas() == [] and "D+1 a D+5" in src.mensagem_vazio() and "2026-11-25" in src.mensagem_vazio()
    r = analise.montar_resposta(src, None, gravar_marco=False)
    assert r["data"] is None and r["servicos"] == [] and r["mensagem"] and r["marco"]["detectadas"] == 0
    try:
        analise.rodar(src, "2026-11-25")
        assert False, "data fora da janela deve ser recusada"
    except analise.DataInvalida:
        pass


def test_pasta_inexistente_ou_sem_totalbus():
    for caso in (pathlib.Path(tempfile.mkdtemp()) / "nao_existe", pasta(siglad1=sigla("2026-11-26"))):
        try:
            ds.PastaSource(caso, hoje=HOJE).datas()
            assert False
        except FileNotFoundError:
            pass


def test_resposta_completa_exclui_nao_se_aplica():
    p = pasta(siglad1=sigla("2026-11-26", ("100", "200"), frota="EXEP46"), totalbusd1=ttbs("2026-11-26", ("100", "200")))
    s = pd.read_excel(p / "siglad1.xlsx", dtype=object)
    s.loc[s["Serviço"].astype(str) == "200", "Frota"] = "FICTICIOES"                   # frota NÃO SE APLICA
    s.to_excel(p / "siglad1.xlsx", index=False)
    r = analise.montar_resposta(ds.PastaSource(p, hoje=HOJE), None, gravar_marco=False)
    assert r["data"] == "2026-11-26" and r["resumo"]["total_servicos"] == 1
    assert [x["servico"] for x in r["servicos"]] == ["100"]


def test_banco_busca_a_janela_d_mais_5():
    chamadas = []

    class Fake(ds.BancoSource):
        def _ler(self, url, arquivo, params):
            chamadas.append((arquivo, dict(params)))
            return sigla("2026-11-26") if arquivo == "sigla.sql" else ttbs("2026-11-26")
    src = Fake("x", "y", hoje=HOJE)
    assert src.datas() == ds.janela_datas(HOJE, 1, 5)
    base = src.carregar("2026-11-26")
    assert base["Juncao"].tolist() == ["ok"]
    assert {c[0] for c in chamadas} == {"sigla.sql", "totalbus.sql"}
    assert all(c[1]["data_ini"] == "2026-11-26" and c[1]["data_fim"] == "2026-11-30" for c in chamadas)
    n = len(chamadas); src.carregar("2026-11-27"); src.extras("2026-11-26")
    assert len(chamadas) == n                                                        # cache: não repete a consulta
    assert Fake("x", "y", data="2026-11-28", hoje=HOJE).datas() == ["2026-11-28"]


def test_sql_usa_intervalo_de_datas():
    for arq in ("sigla.sql", "totalbus.sql"):
        txt = (pathlib.Path(__file__).parent.parent / "sql" / arq).read_text(encoding="utf-8")
        assert ":data_ini" in txt and ":data_fim" in txt and "AS data" in txt


if __name__ == "__main__":
    falhas = 0
    for nome, fn in sorted(globals().items()):
        if nome.startswith("test_") and callable(fn):
            try:
                fn(); print("ok   ", nome)
            except Exception as e:
                falhas += 1; print("FALHA", nome, "->", type(e).__name__, e)
    sys.exit(1 if falhas else 0)
