# ORÇA+ — Changelog

## 0.5.16
- Nova página **Pagamentos por fornecedor** (`/fornecedores`).
- Distribuição mês a mês dos pagamentos de 2026 por fornecedor.
- Total pago, média mensal até o último mês com pagamento importado e estimativa do restante do exercício.
- Exibição do valor vigente dos empenhos de 2026, saldo de empenho e necessidade estimada de novo empenho.
- RP pago permanece separado; o saldo de RP por fornecedor não é inventado: a API do Portal usada pelo ORÇA+ não fornece esse saldo no mesmo conjunto de dados.
- Navegação direta para a nova página e detalhamento dos empenhos de cada fornecedor.

# ORÇA+ 0.5.15.11

- **Intervalo de importação estrito:** todas as fases consultam somente as datas entre `inicio` e `fim` informados na tela.
- Eliminada a expansão automática da Fase 1 até a data atual.
- A barra de progresso e a mensagem de data agora correspondem exatamente ao período solicitado.
- Mantida a trava de persistência para impedir gravação de documentos fora do intervalo.

## 0.5.15.10
- Detecta divergência material entre `valorTotal` e `quantidade × valorUnitario` no histórico de empenhos.
- Mantém o `raw_json` exatamente como retornado pela API, mas usa o valor aproximado calculado na execução quando a divergência é material e sinaliza o empenho para conferência manual.
- Dashboard sinaliza os meses/empenhos com divergência e mostra valor da API versus aproximação.
- Exibe a data de atualização da fonte do Portal da Transparência (referência: 09/09/2026) para contextualizar movimentos posteriores ainda não disponíveis.
- Fase 1 continua usando janela técnica de descoberta, mas não persiste NEs cuja data de emissão esteja fora do intervalo solicitado. Reprocessamento remove NEs futuros gravados por versões anteriores.
- Mantida a Fase 2 baseada em `valorLiquidado` dos impactos do endpoint oficial de empenhos impactados.

## 0.5.15.9
- Corrigido o reprocessamento forçado por fase: antes de importar uma fase, o sistema limpa somente os dados daquela fase para a UG/Gestão selecionada, evitando somar registros antigos aos novos retornados pela API.
- Fase 1 reconstrói os movimentos de histórico da UG/Gestão, pois a data da operação pode ser diferente da data de emissão do NE.
- Fases 2 e 3 limpam documentos, impactos e marcadores apenas dentro do período solicitado.
- Mantida a apuração do Empenhado exclusivamente por `EmpenhoMovimento`; o valor vigente retornado por `/despesas/documentos` não entra no cálculo.

## 0.5.15.8
- Corrigida regressão da Fase 2: o resumo mensal de Liquidação volta a usar `valorLiquidado` dos impactos da API, como na versão conferida anterior.
- Adicionado reprocessamento independente por fase (Empenho, Liquidação e Pagamento), sem obrigar a reimportar as demais fases.
- Mantida a importação completa como opção separada.

# CHANGELOG

## 0.5.15.7
- Fase 1 passa a descobrir empenhos desde a data inicial solicitada até a data atual, sem limitar a descoberta à competência contábil.
- Empenhado mensal continua sendo apurado exclusivamente pelos movimentos do histórico (`EmpenhoMovimento.data_operacao`) dentro do período solicitado.
- Fases 2 e 3 passam a preservar cada linha distinta do endpoint de empenhos impactados por chave SHA-256 do payload, evitando perda de itens/subitens pelo vínculo documento+fase+empenho.
- Reimportação de um documento das fases 2/3 substitui seus impactos antigos pelos impactos atuais retornados pela API, evitando resíduos de versões anteriores.
- Liquidação mensal passa a usar o valor do documento de liquidação, evitando multiplicação causada por múltiplas linhas de impacto.
- Migração automática do MySQL cria a chave dos impactos e remove a restrição antiga que colapsava linhas.

## 0.5.15.6
- Corrige erro 500 no detalhamento mensal de Empenhado: inicializa a lista de saída antes do processamento da fase 1.
- Mantém o detalhamento da fase 1 baseado em `EmpenhoMovimento`, compatível com o cálculo mensal.

## 0.5.15.5

- Corrigido o detalhamento mensal de Empenhado.
- O clique na célula mensal da fase 1 agora consulta `EmpenhoMovimento` pela `data_operacao`, a mesma base usada no cálculo do resumo mensal.
- Consolida múltiplas operações do mesmo NE no mês em uma única linha.
- O detalhamento continua exibindo o empenho normalizado (ex.: `2026NE000001`) e não fica dependente de o `Documento.data_emissao` coincidir com a competência do movimento.

# 0.5.15.4

- Corrigido o mapeamento Docker para `5001:5000`.
- Gunicorn passa a escutar em `0.0.0.0:5000`, compatível com o container.
- Gunicorn configurado com 1 worker para manter o estado dos jobs de importação em memória (`JOBS`) consistente durante a execução. Isso corrige o erro "Importação não encontrada ou expirada" causado por múltiplos workers.
- Mantidas as redes externas `database_network` e `proxy_network`.
- Mantido o uso de MySQL externo, sem serviço `db` no Compose.

# 0.5.3.4
- Docker: aplicação na porta 5001.
- Uso das redes externas database_network e proxy_network.
- Removido MySQL do Compose; schema inicializado pela aplicação na instância MySQL existente via DATABASE_URL.

## 0.5.15.3

- Adicionado Dockerfile e docker-compose.yml com MySQL 8.4.
- Adicionado .dockerignore e .gitignore para não versionar .env, .venv e artefatos locais.
- Adicionado Gunicorn às dependências para execução em container.
- Aplicação configurada para escutar em 0.0.0.0 no container.

# Changelog

## 0.5.15.2
- Aumentados os limites dos campos descritivos de documentos para acomodar os textos completos retornados pela API oficial.
- Corrigida a coluna `modalidade_aplicacao`, que podia falhar com descrições longas como a modalidade 91.
- `database.schema.ensure_schema()` agora amplia as colunas existentes automaticamente, sem exigir `DROP DATABASE`.

## 0.5.14
- Corrigido o Diagnóstico Empenho para exigir somente a data inicial.
- Corrigida a validação que indevidamente exigia início e fim no diagnóstico de um único empenho.
- O Diagnóstico Empenho não usa `prompt()` e mantém o campo do empenho diretamente na tela.

## 0.5.13
- Corrigido o erro `prompt() is not supported` no Diagnóstico Empenho.
- O número do empenho agora é informado diretamente em um campo na tela.
- Mantido o diagnóstico somente leitura, sem alteração no banco.

# CHANGELOG

## 0.5.10
- Corrigida a classificação do RP Pago no resumo mensal sem depender do join entre NE resumido e código SIAFI completo.
- Corrigido o vínculo dos impactos com empenhos pelo código resumido e pelo número do documento.
- Corrigido o detalhamento mensal para exibir o NE normalizado.
- Modal passou a identificar se mostra Empenhado, Liquidações, Pago 2026 ou RP Pago.

# CHANGELOG

## 0.5.9
- Corrige o cálculo da Liquidação para usar `valorLiquidado` dos impactos.
- Corrige o cálculo de Pago 2026 para usar exclusivamente `valorPago`.
- Corrige o cálculo de RP Pago para usar exclusivamente `valorRestoPago`.
- Corrige a listagem mensal de documentos para separar Pago 2026 e RP Pago.
- Mantém pagamentos sem impacto fora dos indicadores classificados.

# Changelog

## 0.5.8
- Diagnóstico 3 fases passa a detalhar todos os documentos retornados pela API.
- Fase 3 exibe os 8 (ou quantos houver) documentos de pagamento individualmente, com valor do documento, favorecido e empenhos impactados.
- Exibe todos os impactos da fase 3, separando Pago 2026 (`valorPago`) e RP Pago (`valorRestoPago`).
- Mantido somente leitura: o diagnóstico não grava nem altera dados no MySQL.

# CHANGELOG

## 0.5.6
- Diagnóstico das três fases passa a exibir exemplos brutos dos empenhos impactados.
- Exibe as chaves reais retornadas pelo endpoint de empenhos impactados.
- Amplia a detecção de campos candidatos a valor dos impactos.
- Não altera nem grava dados durante o diagnóstico.

## 0.5.7
- Corrige leitura do envelope `item` do endpoint de empenhos impactados.
- Armazena `valorLiquidado`, `valorPago` e `valorRestoPago` separadamente.
- Ajusta o cálculo de Liquidação, Pago 2026 e RP Pago.
- Diagnóstico passa a somar os campos corretos por fase.

## 0.5.11
- Adicionada auditoria somente leitura API x MySQL, dia a dia, nas três fases.
- Auditoria separa Pago 2026 e RP Pago e evidencia diferenças por data.
- Dashboard ganhou botão Auditar período.

## 0.5.12
- Added read-only phase-1 diagnostic for missing empenhos.
- Compares the phase-1 API query filtered by UG against an unfiltered query for the same date.
- Allows testing a specific empenho (e.g. 2026NE000001) and inspecting nearby dates.
- No database writes.

## 0.5.15.1
- Fase 1 permanece 100% baseada na API do Portal da Transparência; não usa CSV como fonte de implementação.
- Ao descobrir um empenho pela listagem diária da API, consulta automaticamente `/despesas/itens-de-empenho` e `/despesas/itens-de-empenho/historico`.
- Adicionado modelo `EmpenhoMovimento` para persistir cada operação do histórico com data, operação e valor.
- Empenhado mensal passa a ser calculado pelos movimentos do histórico: INCLUSAO/REFORCO somam e operações de anulação/redução/cancelamento/estorno subtraem.
- Dias da fase 1 já importados sem histórico de empenho deixam de ser considerados completos e podem ser reprocessados.
- Mantida a descoberta por data da API: um empenho alterado posteriormente pode ser descoberto em uma data posterior, mas seu histórico completo recompõe os movimentos anteriores.


## 0.5.17
- Fechamento mensal com conferência API × Portal.
- Quando houver divergência, o valor consolidado do Portal prevalece no dashboard.
- Valores API e Portal permanecem armazenados separadamente em `conferencias_portal`.
- Nova rota `/api/validacao-portal` e botão **Validar × Portal**.
- Modo de homologação usa o snapshot conhecido em `config/portal_referencia_2026.json`.
- Modo live pode ser ativado com `PORTAL_CONSOLIDADO_MODE=live` e `PORTAL_CONSOLIDADO_URL`.
- Meses sem referência Portal não são tratados como zero e permanecem pela API.
- Meses parciais não são comparados com o consolidado mensal integral.


## 0.5.18
- Página Pagamentos por fornecedor destacada no menu e com tabela mensal completa.
- Incluído bloco inicial de fechamento global: orçamento atualizado, orçamento empenhado, falta empenhar, liquidado, pago e RP pago.
- Cálculo global de falta empenhar = dotação atualizada - empenhado fechado pelo ORÇA+.
- Mantida a separação entre visão global do orçamento e análise por fornecedor.

## 0.5.19
- Nova página `/execucao-orcamento` com visão gerencial por categoria.
- Cards iniciais com orçamento conhecido, empenhado, falta empenhar, liquidado e pago.
- Tabela compacta sem rolagem horizontal, comparando orçamento anual, empenhado, liquidado e pago.
- Base de referência 2026 até 15/09/2026 conforme valores de homologação fornecidos.

## 0.5.20
- Cadastro de orçamento por Campus + Categoria (Ação) + Ano + Valor.
- Saldo inicial de Restos a Pagar passou a ser opcional.
- Coluna Orçamento da página Execução passou a vir exclusivamente dos cadastros por ação.
- Execução por ação usa o orçamento cadastrado para calcular percentual e saldo a empenhar.
- Lista de ações carregada em listbox a partir das ações importadas para o campus/ano.

## 0.5.21
- Ação clicável na Execução lista os empenhos relacionados.
- Contagem de categorias com dotação dinâmica.
- Tabela de fornecedores compactada para caber sem rolagem horizontal.
- Campos de Categoria e Valor do orçamento ajustados à largura disponível.
- Nomes longos de ações exibem versão curta nas tabelas, preservando o nome completo no title.

## 0.5.22
- Corrige clique na ação da página Execução: usa data-categoria + event delegation, evitando quebra do atributo onclick quando a ação contém aspas.
- Clique na ação abre o modal e consulta /api/execucao-orcamento/empenhos.
- Clique fora do modal fecha o detalhamento.
