import os

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles

import analise
import marco
import validators as v
from data_source import ExcelSource, BancoSource, PastaSource

BASE = os.path.dirname(os.path.abspath(__file__))
MODO_FONTE = os.getenv("FONTE", "planilha").strip().lower()

if MODO_FONTE == "banco":
    # SIGLA e Totalbus no banco: busca sempre a janela D+1..D+5 (sql/sigla.sql e sql/totalbus.sql)
    FONTE = BancoSource.from_env()
elif MODO_FONTE == "planilha":
    if os.getenv("SIGLA_XLSX") and os.getenv("TOTALBUS_XLSX"):      # modo antigo: duas planilhas explícitas
        FONTE = ExcelSource(caminho_sigla=os.environ["SIGLA_XLSX"], caminho_totalbus=os.environ["TOTALBUS_XLSX"])
    else:                                                           # padrão: pasta relatorios (siglad1..d5 / totalbusd1..d5)
        FONTE = PastaSource(os.getenv("RELATORIOS_DIR") or os.path.join(BASE, "relatorios"))
else:
    raise ValueError(f"FONTE inválida: {MODO_FONTE}. Utilize 'planilha' ou 'banco'.")

app = FastAPI(title="Auditoria de Escala de Veículos")


def _executar(data):
    try:
        return analise.rodar(FONTE, data)
    except analise.DataInvalida as erro:
        raise HTTPException(status_code=400, detail=str(erro))
    except FileNotFoundError as erro:
        raise HTTPException(status_code=503, detail=str(erro))


@app.get("/api/analise")
def analise_completa(data: str | None = None):
    try:
        return analise.montar_resposta(FONTE, data)
    except analise.DataInvalida as erro:
        raise HTTPException(status_code=400, detail=str(erro))
    except FileNotFoundError as erro:
        raise HTTPException(status_code=503, detail=str(erro))


@app.post("/api/revalidar")
def revalidar(id: str = Query(...), data: str | None = None):
    """Nova varredura. `resolvido` = a ocorrência não é mais detectada; `corrigida` = há evidência de correção
    (sumir da consulta, sozinho, não basta: ver marco.py)."""
    regs, ocorrencias, usada, _ = _executar(data)
    marco.atualizar(ocorrencias, usada or "", servicos=regs)
    est = marco.estado_ocorrencia(id, usada or "") or {}
    return {"id": id, "resolvido": not any(o["id"] == id for o in ocorrencias),
            "corrigida": est.get("estado") == "corrigida", "estado": est.get("estado"),
            "motivo": est.get("motivo"), "evidencia": est.get("evidencia", [])}


@app.post("/api/corrigidos/confirmar")
def confirmar_correcao(id: str = Query(...), data: str | None = None):
    """Confirmação manual de uma ocorrência 'a confirmar' (desapareceu sem evidência de mudança)."""
    _, _, usada, _ = _executar(data)
    return {"id": id, "confirmada": marco.confirmar(id, usada or "")}


@app.get("/api/corrigidos")
def corrigidos(referencia: str = "atual", data: str | None = None, formato: str = "csv"):
    """Exporta os corrigidos CONFIRMADOS. referencia: anterior | atual | ambos (atual = encerramento do dia)."""
    if referencia not in ("anterior", "atual", "ambos"):
        raise HTTPException(status_code=400, detail="referencia deve ser anterior, atual ou ambos.")
    usada = data
    if referencia in ("atual", "ambos"):
        regs, ocorrencias, usada, _ = _executar(data)          # varredura final antes de exportar o dia atual
        marco.atualizar(ocorrencias, usada or "", servicos=regs)
    linhas = marco.corrigidos(referencia, data_analise=None if referencia == "anterior" else usada)
    if formato == "json":
        return {"referencia": referencia, "total": len(linhas), "corrigidos": linhas}
    nome = f"corrigidos_{referencia}_{usada or 'todas'}.csv"
    return Response(content=("\ufeff" + marco.para_csv(linhas)).encode("utf-8"), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{nome}"'})


@app.get("/api/plataformas-livres")
def plataformas_livres(hora: str, data: str | None = None):
    regs, _, usada, _ = _executar(data)
    try:
        return v.plataformas_livres(regs, hora, data or usada)
    except ValueError as erro:
        raise HTTPException(status_code=400, detail=str(erro))


app.mount("/", StaticFiles(directory=os.path.join(BASE, "frontend"), html=True), name="frontend")
