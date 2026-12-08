-- SIGLA: frota escalada e dados operacionais da janela D+1 a D+5. Ajustar nomes de tabelas/colunas; manter os aliases (AS ...).
-- A data da escala (AS data) é OBRIGATÓRIA: o cruzamento usa serviço + data (o mesmo número de serviço se repete a cada dia).
-- Parâmetros: :data_ini e :data_fim (a aplicação envia hoje+1 e hoje+5; ex.: hoje dia 25 -> 26 a 30).
SELECT
    s.servico        AS servico,       -- Serviço (conjugados no formato 4243/4244/4245)
    s.frota          AS frota,         -- Frota do veículo escalado (a classe/capacidade são derivadas dela)
    s.tipo_servico   AS tipo_servico,  -- "0 - Normal", "2 - Extra", ...
    s.linha          AS linha,         -- Linha
    s.data           AS data           -- Data da escala
FROM TABELA_SERVICOS_SIGLA s
WHERE s.data BETWEEN :data_ini AND :data_fim
