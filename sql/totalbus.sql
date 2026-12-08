-- Totalbus: serviços comercializados na janela D+1 a D+5. Ajustar nomes de tabelas/colunas; manter os aliases (AS ...).
-- Parâmetros: :data_ini e :data_fim (a aplicação envia hoje+1 e hoje+5; ex.: hoje dia 25 -> 26 a 30).
SELECT
    t.servico     AS servico,      -- chave de cruzamento com a SIGLA
    t.data        AS data,         -- Data do serviço (a aplicação separa os dias por esta coluna)
    t.horario     AS horario,
    t.origem      AS origem,
    t.destino     AS destino,
    t.classe      AS classe,       -- descrição comercial (ex.: "DD - LEITO CAMA")
    t.capacidade  AS capacidade,   -- Capacidade comercializada (cap_ttbs). A auditoria usa Capacidade, não Ocupação
    t.tipo        AS tipo,         -- REGULAR / EXTRA
    t.plataforma  AS plataforma
FROM TABELA_VIAGENS_TOTALBUS t
WHERE t.data BETWEEN :data_ini AND :data_fim
