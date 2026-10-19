## 0.5.75
- Restaura e fixa a coluna de ação “Desvincular” no detalhamento da fatura, mantendo-a visível durante a rolagem horizontal.
- Restaura o campo de data do pagamento no SIAFI por fatura, com migração aditiva segura para bancos existentes.
- A busca padrão usa a data informada até 30 dias depois; sem data, busca desde o primeiro dia da competência por 90 dias.
- Ordena pagamentos por data crescente e inclui filtro por tipo de favorecido, fornecedor/CNPJ, intervalo de datas e valores mínimo/máximo.
- A seleção padrão prioriza fornecedor da fatura, SEM INFORMACAO e Banco do Brasil, mantendo opção para visualizar todos os favorecidos elegíveis.

# Changelog

## 0.5.74
- Restaurada a ação **Desvincular** em cada pagamento já associado à fatura, com confirmação e atualização do saldo após a operação.
- Ampliada a consulta de pagamentos elegíveis para até 60 dias após o fim da competência e sem bloqueio por favorecido, para incluir Banco do Brasil, retenções e documentos DR com fornecedor SEM INFORMACAO.
- Removida a validação que impedia vincular documentos de retenção/garantia apenas por terem favorecido diferente do fornecedor da fatura.
- Mantida a validação de data posterior à competência e o limite para não ultrapassar o valor da fatura.


## 0.5.68
- Corrigida a importação da aba PAGAMENTOS: detecção da linha real de cabeçalho e conversão tolerante de mês/ano/valores.
- Criada a página Processos para listar os processos de pagamento importados ou cadastrados, com busca e filtro por ano.
- Reorganizada a página Faturas em matriz: uma linha por código de contrato e colunas mensais. Duplo clique em uma célula abre cadastro de processo/fatura.
- Adicionado modal de cadastro que faltava no HTML, evitando erro JavaScript por elementos inexistentes.
- Reimportação usa chave de identificação para não duplicar os registros já cadastrados.


## 0.5.61
- Adicionada página Pagamentos por contrato, com visão mensal e detalhamento clicável por contrato ou competência.
- Detalhamento mostra documento, empenho, fornecedor, contrato, descrição, recurso e valores classificados como pagamento do exercício e RP pago.
- Nova consulta independente baseada nos documentos de pagamento e em Empenhos Impactados; documentos sem impacto ficam fora dos totais e são contabilizados no indicador de pendências.

# ORÇA+ 0.5.59

- Retomada da base 0.5.48 como ponto de partida.
- Nova tela **RP** para validar saldo inicial de Restos a Pagar por contrato, filtrando o ano de abertura.
- Cálculo do RP de abertura: empenhado do exercício anterior menos pagamentos vinculados aos empenhos daquele exercício.
- Pagamentos por fornecedor: clique em cada mês para detalhar os documentos e classificar visualmente recurso do ano vigente x RP.
- Tabela de fornecedores com ordenação por cabeçalho e ocultação de grupos de colunas.
- Reserva de RP configurável por duplo clique no cabeçalho, iniciando em 2 meses.
- Inclusão de saldo a empenhar/desempenhar, saldo final e consolidação do saldo final por tipo de recurso.
- Nenhuma dessas telas grava ou altera os dados da execução mensal.

## 0.5.48

- Remove os alertas `⚠` da tabela de **Execução mensal** do Dashboard.
- As divergências de conferência continuam sendo registradas e exibidas na página **Importação e validação → Divergências a verificar**, onde podem ser analisadas e verificadas.
- Mantém o valor oficial do Portal na tela inicial sem sinalização visual que possa sugerir que o valor oficial esteja incorreto.

## 0.5.47

- Corrigida a tela **Execução por ação orçamentária** quando `ExecucaoPortalMensal` ainda não possui fechamento utilizável.
- O endpoint passa a usar o mesmo fallback de leitura do resumo mensal, reconstruindo por competência a partir de movimentos de empenho e impactos de liquidação/pagamento.
- A mesma base passa a alimentar o detalhamento mensal, a execução por ação e os totais, evitando que a tabela mensal tenha valores enquanto a tabela por ação fique zerada.
- Nenhum dado é gravado pelo fallback; ele apenas permite leitura coerente de bases antigas/incompletas.

# ORÇA+ 0.5.45

- Corrige a inconsistência entre a execução mensal, o detalhamento por mês e a execução por ação causada por critérios diferentes de UG/Gestão em bases com registros legados.
- A seleção de `ExecucaoPortalMensal` agora é feita competência a competência: usa UG + Gestão quando houver registros na competência e usa UG como fallback somente quando aquela competência não possuir registros na gestão.
- A mesma regra passa a ser usada pelo resumo mensal, detalhamento de empenhado/liquidado/pago/RP, ações e execução do orçamento.
- Corrige o caso em que o mês apresentava valor no dashboard, mas o clique retornava fechamento oficial de R$ 0,00.
- Mantém separadas execução oficial e linhas detalhadas para auditoria, sem substituir o fechamento do Portal por soma de documentos.
- Testes estáticos: `compileall` concluído sem erros.

# ORÇA+ 0.5.43

- Corrige o detalhamento de liquidações, pagamentos e RP para filtrar simultaneamente UG e Gestão, evitando mistura de documentos de outras gestões.
- Mantém o fechamento mensal exclusivamente em `ExecucaoPortalMensal`, com conferência explícita entre o total documental e o total oficial do Portal.
- Corrige o clique das ações da tela de execução orçamentária: o detalhamento anual passa a usar o fluxo de movimentos de empenho (`EmpenhoMovimento`), em vez do valor vigente acumulado de `Documento`.
- Exibe no detalhe a diferença entre o detalhamento e o fechamento oficial do Portal e o valor atual do NE apenas como referência.
- Versão de teste: 0.5.43.

## 0.5.38

- Corrige a origem do pacote de Despesas: o conjunto `despesas` do Portal é **diário**, com arquivos `AAAAMMDD_Despesas_*.csv`; a versão anterior montava incorretamente `AAAAMM_Despesas.zip`, causando HTTP 403.
- O ORÇA+ passa a buscar o snapshot diário mais recente disponível (data atual e até 7 dias anteriores).
- O snapshot é usado para reconstruir o histórico dos empenhos do período solicitado, sem usar a planilha de validação.
- A execução mensal continua sendo importada pelo conjunto oficial `despesas-execucao`.

# ORÇA+ — Changelog

## 0.5.42
- Corrige o ponto de fallback da importação: falhas 403/405, reset de conexão, timeout e 429/5xx no download dos Dados Abertos agora acionam automaticamente a API oficial do Portal.
- O fallback ocorre no controlador da importação, depois que a tentativa de Dados Abertos realmente falha; a 0.5.41 ainda deixava o erro do ZIP escapar antes de usar a API.
- Mantém retry/paginação/commit em lotes da API da 0.5.41.
- A interface informa explicitamente quando a importação foi concluída via API oficial como fallback.
- A planilha de validação continua fora da implementação.



## 0.5.34
- Corrigida a regressão que fazia o dashboard principal aparecer vazio quando a tabela `execucao_portal_mensal` não tinha registros compatíveis com a gestão cadastrada.
- Consultas da execução mensal agora tentam UG + gestão e, se necessário, UG isoladamente.
- `Execução por ação orçamentária` agora possui fallback para os empenhos já persistidos, evitando a tela "Cannot read properties of undefined"/tabela vazia.
- Botões de atualização de Ações e Empenhos agora recuperam os filtros atuais quando chamados sem parâmetros.
- A indicação de atualização do Portal usa também `ultimo_dia_processado` quando ainda não houver competência na tabela consolidada.
- Não altera a fonte oficial: a prioridade continua sendo o CSV mensal do Portal persistido no MySQL.

## 0.5.35
- Corrige a Execução mensal quando `execucao_portal_mensal` está vazia em bases já importadas.
- Recompõe, somente em leitura, os valores mensais a partir de `EmpenhoMovimento`, `Documento` e `EmpenhoImpactado` já persistidos no MySQL.
- Não exige nova importação do Portal para exibir dados já existentes.
- Mantém o conjunto mensal consolidado do Portal como fonte principal quando disponível.

## 0.5.36
- A importação normal continua usando o CSV de Execução do Portal para o fechamento mensal.
- Acrescenta o pacote oficial `Despesas` do Portal para importar `Despesas_ItemEmpenhoHistorico.csv`.
- EmpenhoMovimento passa a ser alimentado pelos Dados Abertos oficiais, sem depender da API na importação normal.
- Recalcula o valor vigente de cada NE pela soma algébrica dos movimentos oficiais: inclusões/emissões/reforços menos anulações/cancelamentos/estornos/reduções.
- O valor vigente persistido em `documentos.valor` passa a refletir o histórico oficial do Portal, permitindo que execução por ação, fornecedores e detalhamentos usem o valor atualizado.
- Importação forçada reprocessa os movimentos do período; importações normais atualizam o histórico do último mês da janela para capturar alterações posteriores.
- A planilha de validação não participa da implementação.

## 0.5.41
- Torna a API do Portal resiliente a `ConnectionResetError/WinError 10054`, timeout e HTTP 429/5xx, com até 5 tentativas e backoff progressivo por página.
- Mantém cada página como unidade idempotente de processamento; falha de comunicação não exige refazer todas as páginas anteriores.
- A importação por API grava documentos em pequenos lotes, preservando o que já foi confirmado se a conexão cair posteriormente.
- Mantém a chave idempotente de documentos/movimentos para evitar duplicações em novas tentativas.
- Não utiliza a planilha de validação como fonte de dados.

## 0.5.44
- Corrigido erro 500 em `/api/documentos` por referência não importada a `ExecucaoPortalMensal`.
- Reestruturado o endpoint de detalhamento mensal para não misturar fechamento oficial com soma das linhas.
- O campo `total` da interface passa a representar sempre o fechamento oficial de `ExecucaoPortalMensal`.
- O valor das linhas detalhadas fica separado em `total_detalhamento` para auditoria.
- Liquidação, pagamento e RP continuam filtrados por UG + Gestão + fase + mês.
- O detalhamento anual por ação passa a expor o fechamento oficial como `total`, mantendo `total_detalhamento` separado.

## 0.5.46
- Corrigida a seleção do fechamento de `ExecucaoPortalMensal` por competência: linhas zeradas de uma gestão não mascaram registros oficiais não nulos de bases legadas da mesma UG.
- Unificada a regra de seleção no resumo do dashboard e na execução por ação.
- Mantida a separação entre fechamento oficial da execução e detalhamento de empenhos.
- Ajustada a descrição da tela de execução por ação para não apresentar o estoque atual dos NEs como se fosse o fechamento oficial.

## 0.5.60
- Nova página de Restos a Pagar para consulta do saldo disponível de empenhos inscritos em RP.
- Filtro por ano de inscrição e data de corte.
- Classificação de RP baseada exclusivamente em `EmpenhoImpactado.valor_rp_pago`.
- Saldo por contrato, fornecedor, empenho e recurso.
- Detalhamento dos pagamentos RP por empenho.
- Consolidação do saldo disponível por recurso.

## 0.5.67
- Cadastro de fatura por duplo clique na célula mês/contrato da tabela de pagamentos.
- Modal para registrar competência, processo, valor, fornecedor, contrato e descrição.
- Alocação manual de documentos de pagamento em faturas cadastradas/importadas.
- Importação idempotente da aba PAGAMENTOS de planilhas XLSX.
- Cabeçalho e primeira coluna fixos durante a rolagem das tabelas.

## 0.5.71
- Corrige a seleção de pagamentos disponíveis para exigir correspondência do fornecedor da fatura ou de fornecedor associado ao código de contrato.
- Normaliza acentos, pontuação e razão social para comparar fornecedores, sem listar documentos de outros favorecidos.
- Corrige a validação do fornecedor também no momento de salvar a alocação.
- Quando há várias faturas/processos na mesma célula mensal, abre um modal de seleção para acessar o detalhamento de cada uma.

## 0.5.72
- Layout responsivo de largura total, aproveitando a largura do navegador e reduzindo margens laterais.
- Navegação adaptável, formulários e cartões mais compactos.
- Tabelas com rolagem horizontal dentro do próprio contêiner, evitando cortar a página inteira.
- Atualização visual global com hierarquia tipográfica, espaçamentos e estados de foco mais consistentes.


## 0.5.73
- Barra de progresso de pagamento nas células mensais e no detalhe da fatura, com saldo restante/completude no texto exibido ao passar o mouse.
- Edição do valor de lançamentos na página Processos, refletindo o valor atualizado no acompanhamento de Faturas.
- Inclusão de documentos DR com favorecido SEM INFORMACAO na lista de pagamentos disponíveis, além das ordens de pagamento usuais, com identificação explícita do tipo de documento.
