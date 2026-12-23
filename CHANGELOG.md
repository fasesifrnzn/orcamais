# Changelog

## 0.5.241 — Cruzamento por ação orçamentária e gráficos minimalistas
- Filtro do gráfico Orçamento × contratos × despesas substituído por ação orçamentária, usando a classificação configurada em cada contrato.
- Séries de faturas passam a agrupar despesas pela ação do contrato e a comparar com a dotação cadastrada para a mesma ação.
- Incluída série projetada (real + estimativa) pontilhada quando houver estimativa para competências sem fatura real.
- Alinhamento à esquerda dos itens dos filtros múltiplos e suavização das linhas e marcadores dos gráficos.
- Nenhuma migração ou alteração destrutiva de banco de dados.

## 0.5.240 - Classificação de contratos por ação orçamentária
- Substitui o campo operacional de natureza da despesa por seleção/autocomplete das ações existentes em `orcamentos.categoria` para o campus/gestão.
- Persiste a ação no cadastro do contrato (`categorias.acao_orcamentaria`); mantém o campo antigo de natureza apenas como legado, sem apagá-lo nem reutilizá-lo no gráfico.
- Faturas cadastradas herdam a ação orçamentária do contrato associado.
- Gráfico do Dashboard compara, por ação, o orçamento cadastrado no exercício com o total das faturas cadastradas para os contratos classificados naquela ação.
- Migração idempotente adiciona somente uma coluna nullable; não altera nem exclui faturas, contratos, orçamentos ou classificações anteriores.

## 0.5.239 - Autocomplete de natureza da despesa
- Campo Natureza da despesa no Gerenciamento de contratos passa a oferecer autocomplete com opções padronizadas de naturezas usuais da classificação orçamentária federal.
- Mantém a possibilidade de pesquisar digitando código ou descrição e preserva classificações já cadastradas.
- A seleção grava a descrição padronizada no contrato; o gráfico agrupa faturas pela mesma classificação selecionada, evitando variações de escrita entre contratos classificados pela lista.
- Não altera dados existentes nem exige migração de banco.

## 0.5.238 - Natureza da despesa por contrato no dashboard
- Adicionado campo Natureza da despesa ao Gerenciamento de contratos, com gravação no cadastro do contrato.
- Criada migração automática e idempotente para `categorias.natureza_despesa`, sem apagar ou reescrever dados existentes.
- Faturas cadastradas passam a disponibilizar a natureza definida no contrato associado.
- Adicionado gráfico no Dashboard de pagamentos com a distribuição do valor das faturas por natureza da despesa.

## 0.5.237
- Corrige a restauração indevida de registros excluídos: tabelas legadas `faturas_cadastro` e `contratos_gerenciais` deixam de ser reimportadas a cada inicialização.
- Mantém as tabelas legadas intactas para auditoria/rollback; não apaga, limpa ou sobrescreve dados no banco.
- O deploy continua recriando somente o contêiner da aplicação, preservando banco, volumes, vínculos e alterações feitas pelos usuários.

# Changelog

## 0.5.236
- Corrige o critério “Média mensal dos últimos 12 meses”: considera sempre os 12 meses completos anteriores e divide a soma por 12; meses sem lançamentos contam como zero.
- Corrige o critério “Média mensal do exercício anterior”: usa os meses com valores positivos do ano imediatamente anterior ao exercício de referência e divide apenas pela quantidade desses meses.
- Atualiza os rótulos das telas de configuração para explicitar o uso do exercício anterior.
- Não altera nem remove faturas, lançamentos, vínculos ou quaisquer dados existentes no banco.

## 0.5.235
- Corrige a importação por colagem do Excel para aceitar dados com cabeçalhos reconhecidos por aliases ampliados e também linhas copiadas sem a linha de cabeçalho, inferindo Mês, Ano e Valor pelo conteúdo das colunas.
- Mantém a prévia editável e a validação antes da gravação; quando a inferência não é segura, apresenta orientação específica em vez de rejeitar automaticamente os dados.


## 0.5.234
- Adicionada importação por colagem direta de células copiadas do Excel no modal da aba PAGAMENTOS.
- Reconhecimento de colunas por cabeçalho, independentemente da ordem, com prévia editável e validação antes de gravar.
- Mantida a importação existente por arquivo XLSX.

## 0.5.233 — 2026-12-22
- Aperfeiçoa a conciliação automática de recolhimentos fiscais complementares: quando os impactos financeiros do documento de pagamento não existem ou estão zerados, utiliza o valor próprio do documento SIAFI como referência para verificar saldo e permitir a associação à fatura.
- Mantém os impactos financeiros como fonte prioritária quando apresentam valor positivo; o fallback não altera os registros de impactos nem os dados originais do SIAFI.
- Aplica a mesma regra no cálculo do valor já alocado, evitando que documentos complementares válidos sejam ignorados ou que o saldo seja calculado de forma inconsistente.
- Preserva vínculos existentes, a validação de saldo da fatura, a identificação por nota fiscal e os critérios de segurança contra associação ambígua.

## 0.5.232 — 2026-12-22
- Corrige a identificação de pagamentos tributários complementares quando a descrição do pagamento principal lista várias notas/instrumentos de cobrança: todos os números informados antes dos campos de contrato/processo passam a ser considerados, e não apenas o primeiro.
- Mantém os critérios de segurança existentes: correspondência única da NF com a fatura, proximidade temporal, valor positivo, saldo disponível e preservação de vínculos existentes.

## 0.5.231 — 2026-12-22
- Corrige a apresentação e a alocação de pagamentos quando existem impactos financeiros zerados: utiliza o valor do documento como referência operacional, mantendo explícito que não há impacto financeiro confirmado.
- Padroniza o cálculo do valor dos pagamentos na listagem, no seletor, nos pagamentos já vinculados e na validação da alocação.
- Melhora a identificação do processo em liquidações SIAFI usando campo estruturado, descrição e chaves do JSON bruto.
- Diferencia a origem dos registros (liquidação SIAFI ou cadastro manual/importado) e sinaliza possíveis duplicidades entre origens sem excluir ou consolidar registros automaticamente.
- Substitui tooltip CSS sujeito a corte por tooltip global com posicionamento fixo, quebra de linha e rolagem própria.

## 0.5.230 — 2026-12-22
- Exibe ícone de informação com descrição completa nos pagamentos já vinculados à fatura.
- Ajusta a tabela de pagamentos disponíveis para quebrar descrições e caber na largura do modal.
- Padroniza o fechamento de modais por clique no backdrop, preservando cliques dentro do conteúdo.
- Mantém o escopo sem rateio de um pagamento entre processos.

# Changelog

## 0.5.229 — 2026-12-22
- Ao vincular manualmente um pagamento cujo favorecido ainda não está associado ao contrato, permite incluir o fornecedor no contrato usando nome e CPF/CNPJ identificável do documento SIAFI.
- Atualiza o fornecedor da fatura para o favorecido identificado na mesma operação, salvando fornecedor, associação ao contrato e pagamento em uma única transação.
- Impede inclusão automática sem contrato configurado, identificação CPF/CNPJ e nome confiável; impede misturar fornecedores diferentes na mesma operação e trata conflito de unicidade com rollback.

## 0.5.228
- Corrige a extração de números longos de nota fiscal/instrumento de cobrança (até 20 dígitos), incluindo NF-e com 13 dígitos.
- A conciliação por processo considera também o campo estruturado `Documento.processo`, além da descrição.
- Mantém os critérios de unicidade, janela temporal, saldo da fatura e proteção contra mover pagamentos já vinculados.

## 0.5.227 — 2026-12-22
- Ampliada a ação “Atualizar vinculação” para reconhecer pagamentos tributários complementares (ISS, INSS, IRRF e recolhimentos/retenções) que indiquem explicitamente o mesmo número de NF/instrumento de cobrança de um pagamento principal já vinculado.
- A vinculação complementar exige correspondência única da NF com uma fatura, proximidade de até 90 dias em relação ao pagamento-âncora, valor positivo e respeito ao limite do valor da fatura. Casos ambíguos ou que excedam o valor da fatura não são vinculados.
- O resumo da atualização passa a informar quantos vínculos foram criados pela identificação da nota fiscal.

## 0.5.226 — 2026-12-22
- Reformulado o modal de cadastro/edição de processos para seguir o padrão visual do ORÇA+: cabeçalho institucional, hierarquia de conteúdo, campos padronizados, seção de importação SUAP e rodapé consistente.
- Incluídos controles de fechamento no cabeçalho e ao clicar no fundo do modal, sem alterar o fluxo de gravação.

## 0.5.225 — 2026-12-22
- A tela de seleção de pagamentos agora apresenta primeiro os documentos já vinculados à própria fatura, com valores de exercício, RP e total.
- Incluída ação para desvincular individualmente um pagamento da fatura atual. O documento permanece no SIAFI e retorna à lista de pagamentos elegíveis após a atualização.
- Mantida em seção separada a relação de pagamentos vinculados indevidamente a outras faturas, com possibilidade de correção.

## 0.5.224 — 2026-12-22
- Incluídas as colunas Fornecedor e Empenho na listagem de processos.
- No cadastro/edição, o fornecedor e o empenho são selecionados a partir dos vínculos existentes para o contrato escolhido.
- O campo de empenho utiliza a coluna `faturas.empenho_codigo` já existente, sem alteração destrutiva do banco.

## 0.5.223 — 2026-12-22
- Corrigida a classificação visual da competência na matriz: o template efetivamente servido agora usa a regra de quitação por lançamento (baixa manual ou vínculo com percentual individual superior a 85%).
- Mantido o percentual financeiro agregado como informação independente da situação verde/azul da competência.

# ORÇA+ 0.5.222

- Ajustada a regra de quitação da competência: o mês é considerado pago quando todos os lançamentos têm baixa manual registrada ou possuem vínculo de pagamento no SIAFI e percentual individual estritamente superior a 85%.
- A existência de faturas sem vínculo ou com percentual pago igual ou inferior a 85% mantém a competência pendente. O percentual financeiro agregado continua sendo exibido separadamente do critério de situação.

# ORÇA+ 0.5.221

- Incluídos indicadores visuais de vínculo com pagamento SIAFI e de vinculação automática em cada lançamento do modal “Lançamentos desta competência”. A identificação é individual por fatura e não altera o status de quitação.

# ORÇA+ 0.5.220

- Corrigido o cálculo de quitação na matriz de competências: um pagamento vinculado não marca automaticamente todo o mês como pago. O percentual considera os valores efetivamente pagos, e a competência só fica integralmente paga quando a soma quitada cobre todas as faturas cadastradas.
- No modal de lançamentos, o status e a barra de progresso são calculados individualmente por fatura; pagamento parcial ou vínculo existente não equivale a quitação integral. O botão “Pago” registra baixa apenas no lançamento selecionado.

# ORÇA+ 0.5.219

- Corrigida a ordem de inicialização: a coluna `faturas.pagamentos_automaticos` é criada antes de importar a factory Flask e executar consultas ORM.
- Incluído `database/preflight_migrations.py`, idempotente e seguro para banco novo ou existente.

# Changelog

## 0.5.218
- Incluído `deploy.sh` para reconstruir e recriar somente o serviço da aplicação, preservando `.env`, banco de dados e volumes.
- A inicialização executa `database.migrate_startup` antes do Gunicorn; a migração verifica a existência de `faturas.pagamentos_automaticos` e cria a coluna JSON quando ausente.
- Ajustada a nulabilidade do campo ORM para corresponder à migração segura (`JSON NULL`), mantendo o tratamento de lista vazia no serviço de conciliação.
- A migração é idempotente: se a coluna já existir, nenhuma alteração é repetida.

# ORÇA+ — Histórico de versões

## 0.5.217
- Identifica visualmente os vínculos feitos automaticamente pela conciliação por número do processo, com ícone de robô ao lado do indicador de vínculo SIAFI.
- Persiste a origem automática por documento em `faturas.pagamentos_automaticos`, com migração aditiva no início da aplicação.
- Na tela Faturas, qualquer pagamento vinculado (automático ou manual) passa a marcar a fatura como PAGA, conforme solicitado; o valor efetivamente vinculado continua exibido para conferência.


## 0.5.215
- O gráfico Orçamento × contratos × despesas agora permite alternar entre as origens SIAFI e Faturas.
- Na origem SIAFI, os indicadores Orçamento, Empenhado, Liquidado e Pago podem ser selecionados individualmente ou em combinações.
- Os filtros de tipo de orçamento e contrato passaram a aceitar múltiplas seleções por checkbox, inclusive a seleção vazia.
- Na origem Faturas, o gráfico apresenta somente o valor total das faturas cadastradas, agrupado pela competência, sem misturar os indicadores do SIAFI.
- A consulta de Faturas classifica o tipo de orçamento a partir do empenho associado quando disponível; registros sem classificação são agrupados em Outros.

## 0.5.210
- Na página de fornecedores, o modal aberto ao clicar no nome agora apresenta a descrição completa de cada empenho, junto do número, data, contrato, recurso e valor vigente.
- Mantida a consulta restrita aos empenhos do fornecedor e exercício selecionado; não houve alteração de tabelas ou dados do banco.

## 0.5.209
- Desativação anual de contrato remove somente a linha correspondente da matriz, sem recarregar a tabela ou refazer as consultas.

## 0.5.204
- Permite editar o nome/descrição do contrato diretamente no gerenciamento de contratos.
- Permite desativar ou reativar contratos por exercício na tela de faturas; a desativação é bloqueada quando há faturas cadastradas naquele ano.

## 0.5.203 — Gráfico histórico de orçamento, contratos e despesas

- Adiciona ao Dashboard de pagamentos gráfico com dotação orçamentária, empenhado, liquidado e pago, agrupável por mês ou ano.
- Inclui filtros por intervalo de datas, tipo de orçamento (20RG, 20RL, Assistência e Outros) e contrato.
- Cruza empenhos e pagamentos com contratos usando vínculo explícito de empenho, vínculo único de fornecedor e, por último, o campo legado do empenho.
- A consulta utiliza exclusivamente dados já armazenados no banco; não chama o Portal da Transparência.
- A dotação é apresentada como referência anual no agrupamento mensal, sem multiplicação indevida por mês.

## 0.5.202 — Transferência e exclusão de contrato em uma única ação

- Permite selecionar o contrato de destino e concluir transferência de todas as faturas + exclusão do contrato de origem em uma única confirmação.
- Operação executada em uma única transação; em caso de falha, alterações são revertidas.
- A lista de contratos é recarregada imediatamente após o sucesso.
- Exclusão sem faturas permanece direta.
- Remove metadados dependentes do contrato sem apagar registros financeiros.

## 0.5.201 — Transferência e exclusão de contrato em uma única ação

- Permite selecionar o contrato de destino e concluir transferência de todas as faturas + exclusão do contrato de origem em uma única confirmação.
- Operação executada em uma única transação; em caso de falha, alterações são revertidas.
- A lista de contratos é recarregada imediatamente após o sucesso.
- Exclusão sem faturas permanece direta.
- Remove metadados dependentes do contrato sem apagar registros financeiros.

# 0.5.199 — Sugestões de vínculo por processo e fornecedores do contrato

- Modal de seleção de pagamentos passa a exibir os fornecedores associados ao contrato da fatura.
- API identifica pagamentos cuja descrição contém integralmente o número do processo cadastrado na fatura.
- Pagamentos com correspondência exata são destacados e podem ser filtrados ou selecionados como sugestão, respeitando o saldo restante.
- A seleção sugerida não efetiva vínculo automaticamente: o usuário confere e confirma para evitar associação incorreta.

# 0.5.198 — Descrição do pagamento e sugestão automática de vínculo

- Modal de vínculo passa a exibir prioritariamente a descrição do próprio documento de pagamento SIAFI, em vez da descrição do empenho impactado.
- A busca textual identifica números completos de processos cadastrados na descrição do pagamento.
- Quando um único processo/fatura disponível é identificado, fornecedor e competência são pré-selecionados automaticamente. O usuário ainda confirma o vínculo para evitar associação financeira silenciosa ou ambígua.
- Quando há múltiplas correspondências, o sistema informa a ambiguidade e mantém a seleção manual.

## 0.5.197 — Carga inicial leve da tela de faturas

- A matriz inicial de faturas consulta somente dados persistidos no MySQL e recebe totais/indicadores, sem serializar a lista completa de pagamentos de cada fatura.
- Os pagamentos detalhados são carregados sob demanda ao abrir uma fatura, com consulta restrita ao documento ou cadastro selecionado.
- Os indicadores e a listagem de processos deixam de disparar consultas duplicadas na abertura da aba de faturas; a listagem completa é carregada somente quando a aba de processos é aberta.
- A listagem de processos atualiza os indicadores a partir da mesma resposta, eliminando uma chamada adicional de resumo.
- Nenhuma chamada ao Portal da Transparência foi adicionada à abertura da tela; nenhuma tabela ou registro é alterado por esta versão.

## 0.5.195 — Unificação do fluxo de importação individual e multicampi

- A importação de todos os campi passa a executar a mesma sequência da importação individual: Dados Abertos oficiais e documentos individuais pela API.
- A seleção por fase (empenho, liquidação, pagamento ou todas) é aplicada à etapa documental, preservando a etapa de consolidação.
- Falhas transitórias dos Dados Abertos usam o mesmo fallback para a API já utilizado na importação individual.
- Campus sem documentos retornados ficam identificados como concluídos com alerta, em vez de sucesso silencioso.

## 0.5.194 — Retomada automática do acompanhamento multicampi

- O painel de importação multicampi agora tolera falhas transitórias de rede e respostas HTTP 429/502/503/504 ao consultar o andamento.
- Em vez de encerrar o acompanhamento no primeiro `Failed to fetch`, tenta reconectar progressivamente por até 60 tentativas, mantendo o identificador do trabalho e os dados já exibidos.
- Se a conexão não retornar, a mensagem deixa explícito que a importação pode continuar no servidor e orienta a não iniciar uma segunda execução sem conferir o resultado.

## 0.5.193
- Corrige a importação multicampi: "Todas" executa diretamente as três fases documentais da API, sem baixar antes os pacotes mensais de Dados Abertos.
- Exibe atividade durante as chamadas HTTP ao Portal e durante a gravação dos documentos, evitando a falsa impressão de travamento.
- Considera dias consultados sem documentos como conferidos, evitando repetir consultas vazias em toda execução. O reprocessamento forçado continua disponível na importação individual.
- Mantém importação incremental, commits em lotes e preservação dos registros existentes.

## 0.5.192
- Substitui o seletor compacto de fase por opções de seleção visíveis: todas, empenho, liquidação e pagamento.
- Lê a fase marcada e envia o valor correto ao endpoint multicampi.
- Calcula o progresso global a partir do avanço mensal informado pelos serviços, não apenas ao concluir cada campus.
- Registra o horário da última atualização do job e mostra há quanto tempo o servidor não atualiza a tarefa, diferenciando espera de progresso real.

## 0.5.191
- Corrige o carregamento do JavaScript da página de importação com versão explícita na URL, evitando cache antigo do navegador.
- Liga o botão "Importar todos os campi" por addEventListener após o DOM carregar, sem depender de onclick inline.
- Mantém a importação sequencial e o acompanhamento de progresso da versão 0.5.190.

## 0.5.190
- Corrige a ativação do botão "Importar todos os campi" com chamada direta pelo controle da página.
- Exibe progresso imediatamente, campus atual, fase em execução, contagem de documentos/impactos e resultado individual de cada campus.
- Mostra erros HTTP/sessão e respostas inesperadas na própria tela, em vez de falhar silenciosamente.
- Atualiza o estado do job durante as fases de consolidação do Portal e importação da API.

## 0.5.189
- Importação sequencial de todos os campi com UG própria, por fase (empenho, liquidação, pagamento ou todas).
- A importação multicampi não usa reprocessamento forçado: dias/meses já existentes são preservados e o serviço incremental evita duplicações.
- Fases individuais usam a API oficial somente para a fase escolhida; "todas" executa o fluxo completo de Dados Abertos e documentos da API.
- Novo ranking multicampi no dashboard de execução orçamentária, com empenhado, liquidado, pago e percentuais sobre a dotação cadastrada.
- Ranking usa o mesmo cálculo do dashboard individual para manter critérios comparáveis.

## 0.5.188
- Dashboard passa a utilizar exclusivamente os registros da tabela `faturas` como base dos indicadores, gráficos, detalhamento e exportação.
- A API `/api/faturas` aceita `somente_cadastros=1`, retornando os lançamentos cadastrados sem misturá-los com liquidações importadas diretamente do SIAFI.
- KPIs agora mostram valor cadastrado, valor pago/alocado, saldo pendente, quantidade de faturas e contratos envolvidos.
- Evolução mensal, composição por situação, comparação anual e tabela detalhada são calculadas a partir dos cadastros de faturas.
- O orçamento continua sendo consultado separadamente para comparação; referências dos contratos alimentam apenas as estimativas.
- Removida dependência do endpoint de pagamentos agregados e do endpoint de empenhos no carregamento do dashboard. O filtro dimensional foi substituído por filtro de tipo de contrato, pois fonte/natureza não são campos próprios do cadastro atual de faturas.

## 0.5.187
- Reformula o dashboard de pagamentos: remove o quadro de distribuição mensal redundante e corrige responsividade/overflow dos cartões.
- Substitui o seletor múltiplo nativo por busca e seleção múltipla customizada de contratos; a aba por contrato exibe linhas individuais e total geral pontilhado.
- Adiciona aba de evolução agrupada por tipo de contrato, mantendo o total geral de faturas reais + estimadas.
- Adiciona comparativo anual de orçamento, faturas reais, estimadas e projeção total, com filtros por natureza de despesa e fonte/destinação de recursos.
- Expõe fonte/recurso dos empenhos na API de empenhos. Quando filtros dimensionais são aplicados, o orçamento consolidado não é comparado a subconjuntos de faturas: a barra de orçamento é ocultada porque a dotação cadastrada está estruturada por ação/rubrica, sem rateio confiável por fonte/natureza.
- Mantém a regra de projeção de faturas da matriz: referência anual, reajuste e início das estimativas após a última competência real.

## 0.5.186
- Corrige a edição de lançamentos: atualiza a relação da categoria e preserva a chave de origem do registro, evitando colisões de chave única ao editar.
- Acrescenta ao dashboard de pagamentos gráfico mensal comparando pagamentos realizados com orçamento de referência dos contratos selecionados, permitindo seleção múltipla.
- O orçamento mensal é calculado pela referência anual configurada dividida por 12; contratos sem referência são explicitamente sinalizados.

## 0.5.185
- Adiciona dashboard dinâmico de pagamentos com filtros por campus/exercício e busca por fornecedor/contrato.
- Inclui indicadores, tendência mensal, composição Exercício x RP, ranking de contratos, distribuição mensal, detalhamento e pagamentos recentes.
- Consome dados reais do endpoint SIAFI de pagamentos impactados e permite exportação CSV.

## 0.5.184
- Corrige a atualização de lançamentos: grava explicitamente a categoria_id e trata conflitos de chave de importação com resposta JSON 409.
- Adiciona rollback e log de exceção na rota de edição para evitar resposta HTML opaca em erros internos.
- O formulário interpreta respostas não JSON e apresenta o status HTTP e um trecho da resposta para facilitar diagnóstico.

## 0.5.183
- Após excluir lançamento, remove o registro do estado local e atualiza imediatamente o modal, sem manter a linha excluída.
- Atualiza somente a célula mensal e o total do contrato afetado, sem recarregar ou reordenar a tabela inteira.

## 0.5.182
- Corrige o evento de clique do botão Excluir no modal de lançamentos da competência.
- Impede que o catálogo de tipos de contrato recrie automaticamente tipos removidos ao recarregar a tela.
- Mantém a exclusão de tipo condicionada à ausência de contratos associados.

## 0.5.181
- Adiciona opção Excluir no modal "Lançamentos desta competência".
- A exclusão é permitida somente para lançamentos sem pagamentos vinculados ao SIAFI e sem baixa manual registrada.
- Atualiza a lista e a matriz após a exclusão.

## 0.5.180
- Troca o controle de recolhimento por um sinal de menos discreto, que muda para mais ao recolher a linha, sem caixa, borda ou aumento da altura.
- Reforça a regra de peso normal para a quantidade de faturas nas células azuis.

## 0.5.179
- Substitui o botão quadrado de recolhimento por um chevron pequeno, discreto e sem contorno.
- Restaura o rótulo compacto "1 fatura" / "2 faturas" e remove o negrito desnecessário nas células azuis pendentes.
- Exibe cada fornecedor em uma etiqueta individual com borda suave abaixo do contrato.

## 0.5.178
- Reforça a diferenciação visual entre faturas reais cadastradas e estimativas na matriz mensal.
- Faturas reais não pagas passam a ter destaque azul, valor e identificação em maior contraste, mantendo a barra de pagamento em 0% quando ainda não há pagamento registrado.
- Identifica explicitamente a quantidade de faturas cadastradas.

## 0.5.177
- Corrige o dimensionamento responsivo do modal de cadastro de lançamento, impedindo que campos ultrapassem os limites da janela.
- Adiciona controle para recolher/expandir individualmente as linhas de contratos na matriz de faturas.

## 0.5.176
- Integra o leitor HTML do SUAP diretamente ao modal "Importar documentos do SUAP" em Controle de faturas.
- O modal aceita link direto ou ID do processo e apresenta prévia de metadados, links e texto extraído.
- Corrige a comunicação entre a página do ORÇA+ e a extensão.

## 0.5.175
- Adiciona integração experimental com extensão Edge/Chrome para leitura do HTML de processos SUAP autenticados e pré-visualização no formulário de processos.

## 0.5.174
- Torna clicáveis os números dos processos nos lançamentos da competência, abrindo a pesquisa correspondente no SUAP em nova aba.

## 0.5.173 — abrir processo SUAP em nova aba
- Retorna à infraestrutura Docker simples da versão anterior: somente o container Flask principal, sem Playwright, Chromium, navegador remoto ou dependências extras.
- Na tela de importação assistida de faturas, o botão de consulta abre o SUAP em uma nova aba e mantém o ORÇA+ aberto.
- O número informado é copiado para a área de transferência para ser colado na pesquisa do SUAP. A busca e a navegação do processo são realizadas pelo próprio usuário no SUAP.
- Remove da interface a tentativa de consultar processos/documentos por endpoints de API que não estão disponíveis no SUAP do IFRN.


## 0.5.169 — simplificação da integração SUAP
- Remove o serviço separado `suap-browser` (Chromium, Playwright, Xvfb e noVNC), sua imagem GHCR, workflow de publicação e endpoint de status do navegador.
- Remove as variáveis `SUAP_BROWSER_API_URL`, `SUAP_BROWSER_API_TOKEN` e `SUAP_BROWSER_VNC_PASSWORD` do Compose e do `.env.example`.
- Preserva a autenticação OAuth2 do SUAP, o armazenamento criptografado do token, o cliente HTTP da API, a análise inicial de PDF/XML e o fluxo de envio manual de documentos.
- A consulta de processos/documentos permanece condicionada à configuração dos endpoints oficiais confirmados no Swagger autenticado do IFRN.

## 0.5.168
- Corrige o owner do GHCR: workflow usa github.repository_owner; Compose permite configurar GHCR_OWNER.

## 0.5.168
- Corrige a criação do ambiente virtual do serviço SUAP Browser instalando python3.12-venv na imagem.

## 0.5.168
- Corrige build do serviço SUAP Browser: instala dependências Python em virtualenv isolado para evitar conflito com pacotes Debian da imagem-base Playwright.

## 0.5.165
- Publicação da imagem do navegador SUAP no GitHub Container Registry (GHCR), evitando pull de imagem inexistente durante o deploy da Stack.

## 0.5.164 — Infraestrutura de navegador SUAP

- Adiciona serviço isolado `suap-browser` com Chromium persistente, Playwright, Xvfb e noVNC para autenticação interativa pelo usuário.
- Mantém o navegador sem publicação direta de portas; o acesso visual deve ser encaminhado pelo Nginx Proxy Manager na rede externa `proxy_network`, protegido por Access List e HTTPS.
- Adiciona API interna protegida por token para verificar a sessão do navegador, listar abas e navegar somente em domínios oficiais do IFRN.
- Persiste o perfil do navegador em volume Docker para preservar a sessão enquanto válida.
- Corrige a assinatura da rota de listagem de documentos SUAP para receber o número do processo.
- A captura de documentos do processo ainda depende de mapear e validar a navegação/seletores reais do SUAP com uma sessão autorizada; esta versão prepara o navegador, não declara concluída a extração automática.

# Changelog

## 0.5.162 - Gerenciamento completo de tipos de contratos
- Substitui o cadastro avulso de tipos por um botão **Gerenciar tipos de contratos**, que abre um modal.
- Modal permite adicionar, renomear e excluir tipos de contrato.
- Renomear um tipo atualiza automaticamente os contratos do mesmo campus/gestão que utilizavam a classificação anterior.
- A exclusão é bloqueada quando o tipo ainda está associado a contratos, evitando classificações órfãs.
- Tipos padrão e classificações legadas já utilizadas passam a integrar o catálogo gerenciável do campus.
- Os tipos continuam alimentando automaticamente os filtros da matriz de faturas e os campos de cadastro/edição de contratos.

## 0.5.161 - Correção do campo mês de renovação do contrato
- Corrige os campos de mês de renovação no cadastro e na edição de contratos: as opções de janeiro a dezembro passam a ser renderizadas corretamente no HTML, em vez de exibir o código JavaScript literal no menu.
- Mantém a opção “Não informado” e os valores numéricos de 1 a 12 esperados pela API.

## 0.5.160
- A listagem de processos agora ajusta as larguras das colunas ao espaço disponível, sem impor largura mínima que provoque rolagem horizontal; em telas menores, oculta primeiro a descrição e depois a coluna do documento SIAFI para manter as ações visíveis.
- Ações compactadas e reorganizadas em múltiplas linhas dentro da própria coluna, mantendo Editar, Excluir, Autorizar, Vincular SIAFI e Desfazer acessíveis.
- Incluído o botão **Pago** diretamente na listagem para registrar baixa manual integral; quando a baixa for manual, a ação passa a permitir **Desfazer pago**.
- Processos com baixa manual ou com pagamentos SIAFI vinculados que totalizem 100% do valor passam a ser identificados como pagos e destacados em verde.
- API da listagem passa a retornar o total pago, percentual de quitação integral e dados de auditoria da baixa manual.


## 0.5.159
- Adicionado catálogo de tipos de contrato configurável por campus/gestão.
- Novos tipos podem ser cadastrados na tela Configuração de contratos.
- Os tipos cadastrados passam a alimentar automaticamente os campos de contrato e as abas de filtro da matriz de faturas.
- Migração idempotente cria a tabela `tipos_contrato` no deploy, sem intervenção manual no banco.

## 0.5.158 - Correção do vínculo automático de empenhos por fornecedor

- Corrige a identificação de fornecedor na sincronização automática de empenhos, comparando código do favorecido e razão social normalizados (com tolerância a pontuação, acentuação e variações de formatação retornadas pelo Portal da Transparência).
- Ao carregar a configuração de contratos ou associar um fornecedor, vincula os empenhos já importados correspondentes ao fornecedor.
- Preserva empenhos que já estejam vinculados manualmente a outro contrato e evita duplicidades.
- Mantém a sincronização idempotente: novas consultas não criam vínculos repetidos.

# Changelog

## 0.5.156
- Garante referência automática para contratos sem média calculável nos últimos 12 meses: usa a última fatura real disponível como fallback, evitando deixar contratos com histórico sem total projetado.
- Mantém a média dos últimos 12 meses como critério padrão sempre que houver dados suficientes; a última fatura é usada somente quando a média não puder ser calculada.
- Destaca em negrito o total real por contrato e mantém o total projetado em estilo discreto, substituindo o rótulo textual “Proj.” por um ícone de informação com tooltip explicativo.

## 0.5.155
- Corrige a projeção mensal da matriz de contratos para calcular o início da estimativa individualmente por contrato, a partir da competência seguinte à última fatura real cadastrada.
- Contratos com última fatura real em setembro passam a projetar outubro a dezembro; contratos com última fatura em outubro projetam novembro e dezembro.
- Meses anteriores ao primeiro lançamento real permanecem zerados; lacunas entre a primeira e a última competência real não são preenchidas com estimativas.
- Para exercícios futuros sem faturas reais, a projeção considera os 12 meses; no exercício corrente sem faturas, começa no mês atual.
- Mantém a substituição da estimativa pelo valor real quando a fatura é cadastrada e preserva o reajuste anual configurado para o contrato.

## 0.5.154
- Corrige a ordem da migração de `categorias.reajuste_percentual`: a coluna agora é criada dentro de `ensure_schema()` imediatamente após `db.create_all()` e antes de qualquer consulta ORM a contratos.
- A migração de inicialização verifica e garante `categorias.mes_renovacao`, `categorias.reajuste_percentual`, `faturas.empenho_codigo` e os três campos de baixa manual.
- O deploy pelo Docker/Portainer executa `database.create_db` e, em seguida, `database.migrate_startup` antes de iniciar o Gunicorn; falhas de migração interrompem a inicialização com mensagem explícita.
- Migrações idempotentes: criam somente colunas ausentes e preservam os registros existentes.


## 0.5.153
- Corrige a atualização imediata da matriz de faturas após cadastrar ou editar um lançamento: o valor salvo passa a integrar corretamente o estado local (`valor_fatura`), atualizando a célula mensal, o percentual, os totais do contrato e os totais gerais sem recarregar a página.


## 0.5.152
- Adicionado critério de valor de referência pela última fatura real cadastrada.
- Média padrão dos últimos 12 meses considera os meses completos com faturas reais disponíveis; se houver menos de 12 meses, divide apenas pelos meses existentes.
- Contratos sem referência manual passam a receber referência automática pela média dos últimos 12 meses, usada nas projeções.
- Ao vincular fornecedor a contrato, todos os empenhos existentes desse fornecedor são associados automaticamente, preservando vínculos anteriores com outros contratos.
- A consulta de configurações sincroniza novos empenhos importados de fornecedores já vinculados.

## 0.5.151
- Adiciona estimativas mensais de contratos com base no valor de referência anual, respeitando o início da execução e substituindo a estimativa quando a fatura real é cadastrada.
- A matriz apresenta totais mensais do grupo de contratos filtrado e total anual separado entre realizado e projetado.
- Habilita seleção de exercícios futuros, incluindo 2027 e 2028.
- Adiciona percentual de reajuste anual do contrato, padrão 5%, aplicado a partir do mês de renovação nas projeções futuras.
- Inclui migração automática da coluna `categorias.reajuste_percentual`.

## 0.5.150
- Permite vincular um ou vários empenhos SIAFI a cada contrato, com seleção do fornecedor antes da consulta dos empenhos disponíveis.
- Inclui o campo **Empenho utilizado** no cadastro e na edição de faturas; a lista é limitada aos empenhos vinculados ao contrato e ao fornecedor selecionado.
- Exibe o número do empenho no detalhamento da fatura e preserva seu identificador SIAFI no banco de dados.
- Adiciona o mês de renovação do contrato no cadastro e na edição.
- Permite registrar valor de referência por exercício, calculado pela média mensal dos últimos 12 meses completos, pela média mensal do exercício (meses com lançamentos) ou por valor fixo informado.
- Armazena o critério, o valor calculado e a quantidade de meses considerados para auditoria e consulta posterior.
- Inclui migração idempotente para `categorias.mes_renovacao` e `faturas.empenho_codigo`; as novas tabelas de vínculo de empenhos e histórico de referências são criadas pelo `db.create_all()` antes da aplicação iniciar.
- Carrega a lista de empenhos sob demanda e filtrada por fornecedor, evitando aumentar o carregamento inicial da matriz de faturas.

## 0.5.146
- Removido o negrito dos valores da matriz de faturas e do total anual, mantendo tipografia regular.
- Ajustado o tamanho e o espaçamento dos valores para priorizar a exibição completa; reticências ficam restritas aos casos em que o conteúdo realmente não cabe na largura disponível.
- Mantidos os valores completos nos tooltips ao passar o mouse.

## 0.5.145
- Na matriz de faturas, a barra de progresso passa a exibir somente o percentual logo abaixo; ao passar o mouse sobre a barra ou percentual, o tooltip apresenta o resumo completo do pagamento, valor alocado e saldo.
- Substitui “proc.” por “1 fatura” ou “N faturas”, com tipografia maior e mais legível.
- Aumenta a fonte dos valores mensais e do total anual. A visualização arredonda os centavos para facilitar a leitura; quando o conteúdo não couber, aplica reticências. O tooltip preserva e apresenta o valor completo com centavos.
- Substitui o pequeno indicador SIAFI por ícone de elo/link mais visível, com tooltip explicativo.
- Aplica o mesmo padrão visual tanto no carregamento inicial quanto na atualização localizada de uma célula.

## 0.5.144
- A ação **Pago** registra a baixa manual imediatamente, sem confirmação; a confirmação permanece somente para **Desfazer pago**.
- Corrige o erro `Cannot read properties of null (reading '_faturas')`: a lista de faturas e a célula de contexto são capturadas antes da chamada assíncrona, sem acessar `event.currentTarget` após `await`.
- A matriz deixa de exibir o texto “baixa manual”; apresenta apenas o percentual e o status de quitação. Um indicador discreto identifica células com pagamentos efetivamente vinculados ao SIAFI, com tooltip explicativo.
- Compacta tipografia, espaçamentos e barras de progresso da matriz para melhorar a leitura em telas menores.
- Reserva espaço para a rolagem e amplia a coluna **Total anual**, evitando o corte do último dígito.

## 0.5.143
- Corrige a ordem da migração da baixa manual: as colunas `pagamento_manual`, `pagamento_manual_em` e `pagamento_manual_por` são verificadas/criadas imediatamente após `db.create_all()`, antes de qualquer consulta ORM dentro de `ensure_schema()`.
- Resolve a causa do MySQL 1054: a migração anterior estava posicionada depois de consultas a registros legados, que já selecionavam as novas colunas do model e falhavam antes de a migração ser alcançada.
- Mantém a migração idempotente e preserva os dados existentes. A verificação standalone no entrypoint permanece como validação adicional antes do Gunicorn.

## 0.5.142
- Adiciona uma etapa explícita de migração no entrypoint do container, executada após a criação/atualização do schema e antes do Gunicorn.
- Garante a existência de `pagamento_manual`, `pagamento_manual_em` e `pagamento_manual_por` na tabela `faturas`, criando somente as colunas ausentes.
- A migração conecta diretamente pelo `DATABASE_URL`, verifica o resultado e interrompe a inicialização com mensagem clara se a estrutura não puder ser corrigida.
- Mantém os dados existentes e pode ser executada repetidamente sem duplicar colunas.

## 0.5.141
- Corrige o modal de lançamentos da competência para exibir explicitamente as ações **Editar**, **Pago/Desfazer pago** e **Vincular** em cada fatura cadastrada.
- A ação **Vincular** abre diretamente a seleção de documentos do SIAFI, sem passar pela tela intermediária de consulta.
- Ao fechar a seleção de pagamentos ou concluir a vinculação, retorna à lista de lançamentos da mesma competência.
- Diferencia visualmente as ações de baixa manual e vinculação, com botões dimensionados para permanecer visíveis no modal.

## 0.5.140
- Simplifica a baixa de faturas: botão **Pago** registra quitação integral manual sem exigir documento do SIAFI.
- A baixa manual fica identificada com data e usuário, separada dos documentos efetivamente vinculados.
- Permite desfazer a baixa manual sem remover documentos SIAFI já associados.
- Quando a fatura já está marcada como paga, a ação **Consultar** passa a ser **Vincular**, abrindo diretamente a seleção de documentos SIAFI.
- A baixa manual é considerada no percentual de conclusão da fatura e na matriz mensal, sem falsificar a lista de documentos vinculados.
- Migração incremental cria os campos de baixa manual na tabela `faturas`, preservando os registros existentes.

## 0.5.139
- Adicionado botão explícito **Editar** em cada registro da tabela de processos, abrindo o formulário completo para corrigir processo, descrição, competência, ano, contrato, fornecedor e valor.
- O formulário de edição de faturas agora permite alterar contrato/categoria, fornecedor vinculado, mês e ano, além dos campos já editáveis.
- A lista de fornecedores é atualizada conforme o contrato escolhido; quando há um único fornecedor vinculado, ele é selecionado automaticamente.
- API de edição de faturas atualiza a chave estrangeira da categoria, o fornecedor, a competência e a chave de importação do registro.
- Após a edição, a matriz atualiza as células de origem e destino; ao mudar o ano, a visualização acompanha o novo ano de referência.


## 0.5.138
- Ao salvar a edição de um contrato no modal da tela de faturas, o modal é fechado automaticamente.
- Atualiza somente a linha do contrato alterado na matriz (tipo e fornecedores), preservando as demais células e evitando recarregar toda a tabela.
- Reaplica filtros e ordenação após a atualização localizada.

## 0.5.137
- Faturas: clique no código do contrato abre um modal completo de edição das informações gerenciais.
- Modal permite atualizar número, tipo, cor e descrição/objeto do contrato.
- Modal permite associar e remover fornecedores sem sair da página de faturas, com atualização da matriz após as alterações.
- Padronização visual do modal com os demais diálogos da página.

## 0.5.136
- Reorganiza a aba Controle de faturas: busca, situação e ações ficam alinhadas em uma única linha.
- Move as abas de tipo de contrato para o cabeçalho da matriz, imediatamente acima da tabela, reduzindo o espaço entre navegação e conteúdo.
- Mantém a responsividade dos filtros e das abas em telas menores.

## 0.5.135
- Converte o filtro de tipo de contrato da matriz em abas de navegação, mantendo a filtragem por situação.
- Corrige o fechamento do modal de fornecedores por botão, clique no fundo e tecla Esc; padroniza os botões e campos do modal.
- Exibe em cada lançamento da competência uma barra de progresso com percentual vinculado, valor alocado e saldo restante.
- Remove a importação duplicada da aba de processos e utiliza o seletor global de ano do cabeçalho nas duas abas.
- Reforça a limpeza de marcadores/pontos indevidos no início do número do processo exibido na tabela.
- Mantém a edição do processo, inclusive do código de contrato/categoria, pela edição inline e pelo formulário existente.

## 0.5.134
- Move o seletor de ano para o cabeçalho da página e sincroniza a referência de ano entre as abas de controle de faturas e listagem de processos.
- Simplifica os filtros da matriz: mantém fornecedor/descrição, tipo de contrato e situação; remove filtros redundantes de contrato e competência.
- Move a importação para o cabeçalho e cria fluxo assistido com leitura prévia, edição dos registros e confirmação antes de gravar.
- Faz o botão Cadastrar fatura abrir diretamente o formulário, permitindo selecionar contrato/categoria e mês quando não há uma célula de origem.
- Após cadastrar ou editar, atualiza a célula e o total da linha localmente, sem reconstruir toda a matriz; preserva atualização completa apenas quando o contrato ainda não existe na matriz.

## 0.5.133
- Corrige o envio da competência herdada da célula ao cadastrar lançamento, evitando validação indevida de mês/ano.
- Valida o valor monetário em formato brasileiro (ex.: 15.249,67) com conversão decimal segura.
- Carrega os fornecedores vinculados ao contrato no modal: seleciona automaticamente quando há apenas um e apresenta combobox quando há vários.
- Mantém o fornecedor selecionado no cadastro e na edição do lançamento.

## 0.5.132
- Na matriz de controle de faturas, permite ordenar por contrato, por cada mês e pelo total anual ao clicar nos títulos das colunas.
- Adiciona filtro por tipo de contrato, incluindo opção para contratos sem tipo informado.

## 0.5.131
- Corrige a ordem da migração de categorias: adiciona numero_contrato e tipo_contrato imediatamente após create_all(), antes das consultas ORM, em bancos MySQL já existentes.

## 0.5.129
- Configuração de contratos: exibe os nomes dos fornecedores associados diretamente abaixo do código do contrato na primeira coluna.
- API de contratos: recupera o nome do fornecedor pelo cadastro de empenhos quando vínculos antigos não possuem `fornecedor_nome`, mantendo o código como fallback.

## 0.5.83
- Permite vincular documentos de dedução mesmo quando o favorecido não está associado ao fornecedor do contrato, desde que o documento esteja identificado como SEM INFORMACAO/NAO INFORMADO.
- A validação no servidor aceita esses documentos independentemente do prefixo do número (DR, DF ou outro), mantendo as regras de competência, não duplicidade e limite financeiro.

## 0.5.82
- Corrigida a validação de competência ao vincular pagamentos a faturas: aceita documentos com data dentro do mês da competência (inclusive), rejeitando apenas documentos anteriores ao primeiro dia do mês.

## 0.5.81
- Na janela de vinculação de pagamentos em Faturas, adiciona filtros por favorecido (fornecedor da fatura, SEM INFORMACAO, demais ou todos), mês, datas inicial/final e faixa de valores.
- A seleção mantém os códigos dos documentos marcados mesmo quando filtros ocultam linhas, e informa a quantidade de pagamentos exibidos.

## 0.5.80
- Corrigida a seleção manual de faturas em Todos os pagamentos: lista de fornecedores preenchida também a partir dos fornecedores associados ao contrato quando o campo da fatura está vazio.
- A competência/fatura fica vazia até selecionar o fornecedor e passa a listar apenas faturas compatíveis; o botão de vínculo exige fornecedor e fatura selecionados.

## 0.5.79
- Na página Todos os pagamentos, limita visualmente a descrição e exibe o texto completo ao passar o mouse (tooltip).
- Oculta por padrão documentos sem fornecedor informado; adiciona checkbox para incluí-los. Os filtros por faixa de valor permanecem disponíveis para refinar a consulta.

## 0.5.78
- Na vinculação manual de pagamentos, separar a escolha em dois campos: fornecedor e competência mensal da fatura; filtrar as faturas do segundo campo pelo fornecedor selecionado e sugerir correspondência com o fornecedor do pagamento.

## 0.5.77
- Dashboard inicia com a data final no último dia do mês atual, evitando limitar a execução mensal ao mês anterior após importações recentes.

## 0.5.74
- Permite diferença de até R$ 0,02 na soma dos pagamentos vinculados à fatura, para tolerar arredondamentos. A interface informa quando a seleção excede o valor nominal dentro dessa tolerância.

# Changelog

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

## 0.5.75
- Na seleção de pagamentos de Faturas, incluir documentos com data a partir do primeiro dia da competência clicada (inclusive).
- Exibir documentos do fornecedor da fatura e documentos sem informação de favorecido, mesmo quando o documento sem informação não tiver prefixo DR.
- Continuar excluindo documentos já vinculados a outra fatura e documentos sem valor pago positivo.

## 0.5.76
- Nova página Todos os pagamentos com filtros por fornecedor/código, documento/descrição, intervalo de datas e faixa de valores.
- Indicação visual de documentos vinculados (verde) e disponíveis (amarelo), com referência à fatura vinculada.
- Ação para vincular pagamento disponível a uma fatura existente, escolhendo contrato e competência.


## 0.5.84
- Permitir desvincular individualmente um documento de pagamento no detalhe da fatura.
- Solicitar confirmação antes da desvinculação e atualizar o saldo/alocação após a operação.
- O documento de pagamento permanece no sistema e fica disponível para nova vinculação, sujeito às validações existentes.


## 0.5.85
- Permite informar na fatura a data do pagamento no SIAFI.
- Permite localizar documentos de pagamento de todos os favorecidos nessa data e sugerir uma combinação que totalize o saldo da fatura.
- Mantém as validações de vínculo duplicado e limite financeiro.


## 0.5.86
- Tratar a data de pagamento informada no SIAFI como início da busca, e não como data exata.
- Buscar documentos de todos os favorecidos entre a data inicial e os 30 dias seguintes, incluindo retenções e depósitos em garantia registrados depois do pagamento principal.
- Ajustar a sugestão de combinação exata e os filtros iniciais para usar a mesma janela de 31 dias.
- Permitir que a validação do servidor aceite documentos de favorecidos diferentes dentro dessa janela, mantendo as regras de duplicidade e limite financeiro.

## 0.5.88
- Unifica a página Pagamentos: controle de pagamentos e saldos recolhível por padrão acima dos filtros e da listagem de documentos.
- Adiciona página Empenhos com quadro de controle recolhível e consulta detalhada com filtros por fornecedor, número e faixa de valores.


## 0.5.89
- Unifica Faturas e Processos em uma única página.
- O quadro Controle de faturas fica recolhido por padrão e pode ser expandido/recolhido.
- A lista de processos, filtros, importação da aba PAGAMENTOS e edição de valores fica abaixo do quadro.
- Menu passa a exibir um único acesso para Faturas e processos.

## 0.5.90
- Corrige o quadro de pagamentos para exibir todos os contratos gerenciais cadastrados, mesmo sem pagamentos no exercício, com valores zerados.
- Exibe os fornecedores vinculados ao contrato cadastrado quando disponíveis.
## 0.5.91
- Corrige a rota da página `/empenhos`, que estava ausente apesar de existir a API e o template.
- Reduz consultas SQL repetidas no carregamento de pagamentos e no painel de fornecedores, carregando impactos financeiros em lote.
- Mantém os cálculos e vínculos existentes; requer validação funcional no ambiente com banco real.

## 0.5.92
- Restaura links clicáveis na tabela de controle de pagamentos: contrato, fornecedores, valores mensais e total pago abrem o detalhamento dos documentos associados.
- Permite consultar documentos por competência, inclusive competências zeradas para investigar ausência de impactos.

## 0.5.93
- Corrige consulta de empenhos para retornar registros individuais com número, data, fornecedor, natureza e valores financeiros.
- Otimiza a listagem de pagamentos carregando impactos em lote, eliminando consulta SQL por documento.
- Remove chamada paralela redundante à API de fornecedores no quadro de pagamentos.
- Exibe tempo de resposta da consulta do quadro de pagamentos para apoiar a medição de desempenho.

## 0.5.94
- Removido o quadro de controle de empenhos e saldos; a página apresenta somente filtros e lista de empenhos.
- Adicionada ordenação clicando nos cabeçalhos das colunas.
- Número do empenho abre histórico de emissão, reforços, anulações e uso por liquidações/pagamentos.

## 0.5.95
- Tornar clicável o número de cada pagamento na listagem para abrir modal com os detalhes disponíveis, incluindo descrição completa, fornecedor, valores, classificação orçamentária, impactos por empenho e faturas vinculadas.

## 0.5.96
- Extrair do HTML do Portal da Transparência a etiqueta “Dados atualizados até” e persistir a data e o horário da consulta.
- Exibir a data oficial de atualização na página inicial.
- Executar a rotina incremental diariamente às 07:00 (fuso configurado), avançando a importação a partir do último dia importado e respeitando a data publicada pelo Portal e a data atual.

## 0.5.97
- Corrige a rotina diária para reprocessar uma janela móvel de até 45 dias (configurável por AUTO_SYNC_LOOKBACK_DAYS), evitando que marcadores com zero documentos impeçam novas tentativas de importação.
- Limita a janela à data oficial publicada pelo Portal e à data corrente.

## 0.5.98
- A importação normal passa a executar também a importação de documentos individuais via API após atualizar o consolidado mensal de Dados Abertos.
- O histórico da execução passa a distinguir os resultados do consolidado e dos documentos; zero documentos gera aviso explícito.

## 0.5.99
- Após atualizar o consolidado dos Dados Abertos, a importação normal executa também a API oficial para persistir documentos individuais e impactos.
- Zero documentos na etapa API gera status de alerta, não sucesso silencioso.
- Reprocessamento da fase de empenhos limita a limpeza do histórico de movimentos ao intervalo solicitado.

## 0.5.100
- Completa o modal de execução por ação com empenhos emitidos no exercício que não possuem movimento de empenho relacionado/importado.
- Identifica a origem do valor de cada linha para distinguir fluxo do exercício de valor vigente do documento e evitar misturar os conceitos no total oficial.

## 0.5.101
- Adiciona filtro em lista suspensa por ação orçamentária na página Empenhos.
- A API de empenhos passa a incluir a ação de cada documento para permitir a filtragem na tabela.

## 0.5.103
- Cadastro de alterações de rubrica com transferência de valores entre categorias e centralização para a Reitoria.
- Valores das rubricas exibidos já consideram débitos e créditos registrados; valida saldo disponível na origem.

## 0.5.104
- Execução orçamentária passa a somar documentos únicos importados da API separadamente por fase: empenho, liquidação e pagamento.
- Impactos são usados somente para atribuir a ação quando a própria descrição do documento não a informa.

## 0.5.105
- Coluna Orçamento da Execução passa a refletir dotação cadastrada ajustada por transferências internas e centralizações para a Reitoria.

## 0.5.106
- Padroniza a identificação dos empenhos no detalhamento da execução para o formato AAAANE + sequência de seis dígitos, inclusive quando a fonte retorna apenas o sufixo numérico.

## 0.5.107
- Corrige a API da página Execução para calcular empenhado, liquidado e pago pela soma dos documentos únicos importados por fase, em vez do fechamento ExecucaoPortalMensal.
- Mantém os valores de orçamento ajustados pelas transferências internas e centralizações para a Reitoria.

## 0.5.108
- Corrige falha de inicialização: restaura app/services/execucao_service.py, que havia sido sobrescrito indevidamente pelo conteúdo do controller e causava importação circular de ExecucaoService.

## 0.5.109
- Corrige total de liquidações: quando o documento da API não traz valor principal, soma os valores_liquidado dos itens impactados retornados pela API, sem duplicar a mesma chave de impacto.

## 0.5.110
- Corrige rota de pagamentos: define o mapa de empenhos usado para recuperar descrição completa e vínculos, evitando erro 500/HTML na API.
- Melhora mensagem da tela quando a API retorna resposta não JSON.

## 0.5.111
- Execução: adiciona modal de documentos por fase (empenhado, liquidado e pago), acessível pelos valores por ação e pelos totais gerais.
- O modal exibe documento, data, fornecedor, ação, descrição, valor original e valor contabilizado.
- Explicita que pagamentos de Restos a Pagar podem fazer o pago superar a liquidação do exercício.

## 0.5.113
- Processos: edição de registros por duplo clique ou botão, inclusão por modal, exclusão com confirmação e edição de processo, descrição, mês, ano, contrato, fornecedor e valor.
- Ano de novos registros preenchido com o ano corrente; mês em lista de seleção e contrato com lista de códigos já cadastrados, permitindo novo código.
- Identificação visual por cor do contrato, com paleta automática e possibilidade de definir uma cor para todos os registros do mesmo contrato.
- Autorização individual ou em lote registrada com data/hora e usuário responsável.
- Vínculo do processo a documento de pagamento importado do SIAFI; status visual muda de pendente para autorizado e depois pago.
- Migração aditiva dos novos campos de auditoria e vínculo SIAFI, sem apagar registros existentes.
- Mantida a regra da página Pagamentos: somente documentos do exercício vigente e sem somar Restos a Pagar.

## 0.5.114
- Unifica a lista avançada de processos dentro da página Faturas e processos; a rota /processos passa a abrir a mesma página integrada.
- Reorganiza a navegação com sidebar e identidade visual inspirada no SUAP.
- Adiciona login institucional SUAP/IFRN com OAuth2 Implicit, validação do token em /api/rh/meus-dados/ e sessão Flask.
- Protege páginas e APIs por sessão autenticada; inclui logout e endpoint de status da sessão.
- Registra autorizações com a identidade retornada pelo SUAP na sessão, não por nome digitado pelo operador.
- Permite selecionar processos já autorizados; adiciona desfazer autorização e exclusão em lote, bloqueando exclusão/desautorização de processos pagos no SIAFI.
- Adiciona ordenação clicável nos cabeçalhos e oculta a coluna Fornecedor na grade de processos.
- Configura variáveis SUAP_CLIENT_ID, SUAP_REDIRECT_URI, SUAP_BASE_URL e SUAP_SCOPE no Compose e no .env.example.
- O login SUAP requer cadastro de aplicação OAuth e configuração do Client ID e Redirect URI no Portainer; não utiliza Client Secret.

## 0.5.115
- Processos: remove o campo de identificação manual da autorização SUAP; o frontend envia somente os IDs e a API registra automaticamente o usuário da sessão autenticada.
- Modal de autorização informa, apenas como confirmação visual, o usuário autenticado retornado pela sessão.

## 0.5.116
- Processos: duplo clique habilita edição diretamente na linha da tabela, com salvar/cancelar.
- Processos: botão flutuante (+) na borda superior da tabela insere uma linha nova em branco na primeira posição, já em edição; o botão Adicionar processo usa o mesmo fluxo.
- Cadastro e edição inline reutilizam as rotas existentes de criação e atualização, preservando o fornecedor existente nas edições.

## 0.5.117
- Corrige o template efetivamente incluído na página Faturas e processos (`processos_conteudo.html`): duplo clique edita a própria linha e botão flutuante (+) insere linha nova editável no topo.
- Remove o campo de usuário do modal de autorização SUAP no template efetivamente exibido; o backend registra exclusivamente a identidade da sessão autenticada.
- Substitui o botão Editar por edição inline na tabela.

## 0.5.118
- Consolida a gestão de processos em uma única página canônica (`/faturas`); `/processos` redireciona para ela e o template duplicado não utilizado foi removido.
- Refaz a edição inline para manter mês e ano na mesma linha, com campos compactos e altura uniforme.
- Melhora o botão flutuante de inclusão e o acabamento visual da tabela.
- Remove a edição de cor do cadastro do processo. A cor passa a ser configurada centralmente em Configuração de contratos e aplicada às linhas correspondentes.
- Adiciona persistência da cor do contrato gerencial com migração de schema compatível com bancos existentes.
- Atualiza o estilo global para uma interface mais clara, limpa e consistente.

## 0.5.119
- Cadastro de fatura pela célula contrato/mês: modal compacto solicita apenas valor, número do processo e descrição em uma linha.
- Contrato/categoria, fornecedor vinculado e competência são preenchidos automaticamente a partir da célula selecionada e da configuração de vínculos.
- Clique em qualquer mês/linha abre o cadastro; células com lançamentos existentes informam quantos já estão cadastrados, permitindo múltiplos lançamentos na mesma competência.
- Botão de cadastro geral mantém compatibilidade e usa competência atual.

## 0.5.120
- Menu lateral recolhível, com botão para ocultar/reabrir e preferência mantida no navegador.
- Edição inline da lista de processos ajustada para manter mês/ano e contrato em uma única linha, sem exibir seletor de cor.
- Cores padrão distintas para contratos novos e atualização automática dos contratos antigos que ainda utilizavam a cor neutra.
- A edição manual das cores permanece exclusivamente em Configuração de contratos.

## 0.5.121
- Botão de adicionar linha redesenhado como botão circular com sinal de mais centralizado, posicionado sobre a borda superior da tabela.
- Hover/foco do botão destaca visualmente a primeira linha como área de inserção.
- Botões Salvar e Cancelar da edição inline padronizados com os componentes visuais do sistema, incluindo estados de hover e foco.

## 0.5.122
- Botão de adicionar reduzido e suavizado, com fundo branco e símbolo verde; no hover, recebe preenchimento verde.
- Botão alinhado exatamente à divisão entre o cabeçalho da tabela e a primeira linha de dados.
- O destaque de inserção passa a ser a borda superior da primeira linha, no ponto em que a nova linha será criada.

## 0.5.123
- Registro da autorização SUAP executado diretamente, sem modal de confirmação, usando a identidade da sessão autenticada.
- Mantida a confirmação explícita somente para desfazer uma autorização.
- Ações da linha autorizada organizadas em uma única faixa horizontal.
- Botão de adicionar alterna para menos enquanto uma nova linha está em edição; ao clicar, remove a linha não salva e retorna ao estado de adicionar.

## 0.5.124
- Corrigida exceção JavaScript causada por referência a elemento de identidade de autorização que foi removido junto com o modal. A falha interrompia a renderização e deixava a lista de processos vazia.
- Corrigido o grid do layout quando o menu lateral é ocultado: o conteúdo passa a ocupar a única coluna disponível, sem ficar comprimido em uma faixa estreita.
- Reforçados os limites de largura e o comportamento responsivo da área principal e da tabela de processos.

## 0.5.125
- Padronizados os botões da página Faturas e Processos, incluindo pesquisa, importação, ações da tabela e modais, com dimensões, bordas, tipografia e estados de interação consistentes.
- Ações dos processos reorganizadas em uma única linha; exclusão individual convertida em botão compacto de remoção.
- Data e hora completas da autorização no SUAP e do pagamento no SIAFI exibidas na situação do processo.
- Lista inicial ordenada pela data/hora de cadastro mais recente.
- Modal de vínculo SIAFI redesenhado como tabela pesquisável de documentos candidatos, ranqueados por correspondência de processo, fornecedor, valor e proximidade da competência; mantém somente documentos de pagamento do exercício vigente e exclui registros identificados como RP.
- Células mensais já cadastradas passam a abrir uma lista dos lançamentos existentes, com consulta, edição dos cadastros manuais e inclusão de novos lançamentos na mesma competência.
- Criada atualização de cadastro de fatura/processo manual pela API, preservando os dados de contrato, fornecedor e competência associados ao lançamento.

## 0.5.126
- Reposicionado e reforçado o botão flutuante de inclusão de linha, com camada de interação própria para evitar sobreposição por elementos da tabela.
- Corrigida a exibição do número do processo, removendo pontuação residual no início do valor.
- Alinhamento consistente entre títulos e conteúdos da tabela de processos, com larguras de colunas recalibradas.
- Ação de exclusão voltou a exibir o texto “Excluir”, com dimensão e alinhamento compatíveis com os demais botões.
- Campos de busca, seleção de ano, importação e botões da barra de processos padronizados em altura, tipografia, bordas e estados de foco/hover.
- Modal de lançamentos identifica explicitamente o código do contrato e a competência (mês/ano).
- Fluxo de inclusão e edição a partir do modal de lançamentos mantém a lista aberta por trás; ao salvar ou cancelar, retorna à mesma competência, sem reiniciar a navegação.
- Corrigido o botão “Adicionar lançamento nesta competência”, que agora abre diretamente o formulário de novo lançamento sem reabrir o seletor.
- Estado aberto/recolhido do painel “Controle de faturas” salvo por usuário autenticado no navegador.
- Adicionados filtros de contrato/categoria, mês de competência e situação (sem lançamento, sem pagamento, parcial e integralmente paga), além do filtro existente por ano e fornecedor/descrição.

## 0.5.127
- Normalizado o módulo de faturas/processos em duas tabelas relacionais: `categorias` e `faturas`.
- `categorias` centraliza o código textual do contrato, descrição e cor, com unicidade por UG, gestão e código.
- `faturas` armazena `categoria_id` como chave estrangeira; o código do contrato não é mais repetido em cada lançamento.
- Cadastros manuais, edição, inclusão pelo modal e importação de planilhas localizam ou criam automaticamente a categoria quando o código ainda não existe.
- Configuração de contratos e vínculos com fornecedores passam a utilizar a tabela `categorias`.
- Migração automática preserva os dados de `faturas_cadastro` e `contratos_gerenciais`, copiando os registros para as novas tabelas sem apagar as tabelas legadas.

## 0.5.128
- Reorganiza a página de faturas e processos em duas abas: Controle de faturas e Listagem de processos.
- Adiciona dashboard com total de registros, pendências de autorização SUAP, pendências de vinculação SIAFI e pagamentos concluídos.
- Ajusta a matriz mensal de faturas para aproveitar melhor a largura disponível, com colunas dimensionadas e comportamento responsivo.
- Reestrutura a configuração de contratos em uma única tela, sem aba separada para fornecedores.
- Exibe fornecedores associados logo abaixo do código do contrato.
- Permite expandir a linha do contrato para associar ou remover fornecedores sem sair da listagem.

## 0.5.147
- Diferencia visualmente as células de competências integralmente pagas das demais células cadastradas: pagamentos completos recebem fundo verde suave e indicador percentual verde; pendentes e parciais mantêm o fundo azul. A regra é aplicada tanto no carregamento inicial quanto na atualização localizada da célula.

## 0.5.149
- Exibe centavos nos valores mensais por contrato e nos totais anuais, preservando o valor integral no tooltip quando a largura da célula exigir truncamento visual.
- Adiciona uma linha TOTAL GERAL ao final da matriz, com o somatório de cada mês e do ano, sempre com duas casas decimais.
- Mantém a linha de total geral no rodapé da matriz durante a rolagem, ordenação e aplicação dos filtros.
- Atualiza os totais gerais após a atualização localizada de uma célula, sem recarregar toda a tabela.


## 0.5.157 - Atualização imediata das projeções após alterar referência

- Após salvar o valor de referência anual de um contrato, a matriz de faturas é recarregada via API sem atualizar a página inteira.
- Recalcula valores estimados por competência, total real/projetado do contrato e totais gerais imediatamente.
- Preserva a posição de rolagem da matriz e mantém filtros/ano selecionados.


## 0.5.163 — Importação assistida de documentos SUAP
- Adiciona conector HTTP autenticado para consulta de processos, listagem e download de documentos, com caminhos configuráveis após validação no Swagger institucional.
- Persiste access token OAuth cifrado no MySQL, sem incluí-lo no cookie Flask.
- Adiciona modal Importar do SUAP na página de faturas e prévia de análise de PDF/XML.
- Adiciona extração inicial de campos fiscais em XML e PDFs com texto pesquisável.
- Adiciona migração automática idempotente da tabela suap_tokens no deploy.
- Mantém a confirmação manual; esta versão não cria faturas automaticamente nem executa OCR.


## 0.5.196 — Otimização do carregamento de faturas

- Reescrita da API `/api/faturas` para carregar impactos e documentos em lote, removendo consultas N+1 nos loops de liquidações, pagamentos e cadastros manuais.
- Associação de pagamentos automáticos limitada aos empenhos presentes nas liquidações do ano/campus consultado.
- Migração idempotente de índices compostos em `documentos`, `empenhos_impactados` e `faturas`.
- Mantidos os formatos JSON retornados pela API e os dados existentes.


## 0.5.200 — Organização e vigência de contratos
- Permite reordenar tipos de contrato com ordem persistida no banco e refletida nas abas de faturas.
- Adiciona disponibilidade por exercício; ausência de configuração mantém contratos ativos para preservar compatibilidade.
- Adiciona prévia de faturas vinculadas, transferência em lote para outro contrato e bloqueio seguro da exclusão enquanto houver faturas.
- Migração idempotente para `tipos_contrato.ordem` e `contratos_exercicios`; não altera faturas existentes.

## 0.5.205
- Página de fornecedores: exibe contratos vinculados, permite incluir/remover vínculos, filtra pendências e lista apenas fornecedores com pagamentos no exercício selecionado.

## 0.5.206
- Página de fornecedores: exibe somente fornecedores com pagamentos do exercício selecionado; RP pago isoladamente não inclui fornecedor com total mensal zerado.


## 0.5.207
- Matriz de faturas: substitui o botão textual de vigência por ícone discreto junto ao controle de recolher a linha.
- O ícone de desativação aparece somente para contratos sem faturas no exercício selecionado.
- Contratos desativados no exercício deixam de aparecer na matriz; a reativação permanece disponível somente na configuração de contratos.
- Remove o aviso redundante “Com faturas no exercício”.


## 0.5.208
- Ícone de desativação anual redesenhado como controle minimalista sem fundo ou contorno de botão.
- Ícone alinhado imediatamente após o nome do contrato, com forma circular simétrica e sinal de menos.
- Tooltip explica que a desativação oculta o contrato no exercício atual e que a reativação é feita no gerenciamento de contratos.

## 0.5.211 — seleção contextual de pagamentos da fatura
- A lista de pagamentos disponíveis prioriza o fornecedor informado na fatura; sem resultados, usa os fornecedores vinculados ao contrato; sem correspondências, amplia para todos os pagamentos elegíveis.
- Correspondências exatas do número do processo são incluídas mesmo quando o favorecido do documento diverge e vêm pré-selecionadas, limitadas ao saldo restante da fatura.
- Removidos os dois botões de seleção redundantes da janela; o critério aplicado fica explicitado e o filtro inicial acompanha a prioridade encontrada.


## 0.5.212 — Pesquisa de fornecedor por CNPJ em contratos
- Adicionado campo de pesquisa no gerenciamento de fornecedores de cada contrato.
- A busca filtra em tempo real por nome ou CNPJ/código do favorecido, aceitando CNPJ com ou sem pontuação.
- A associação continua usando o código original do fornecedor, sem alterar os vínculos existentes ou o banco de dados.

## 0.5.213 — Auditoria e correção de vínculos de pagamentos
- O seletor de pagamentos passa a identificar documentos já vinculados a outras faturas dentro do período consultado.
- Exibe a fatura atualmente responsável pelo vínculo, com fornecedor, competência, processo e contrato.
- Permite desvincular o documento diretamente no seletor; após a operação, a lista é atualizada e o pagamento pode ser selecionado para a fatura atual.

## 0.5.214
- Restringe a auditoria de pagamentos já vinculados às correspondências exatas do processo da fatura, exibindo somente os vínculos pertinentes para possível desvinculação.
- Ativa a pesquisa de fornecedores por nome ou CNPJ no gerenciamento de contratos, filtrando o seletor em tempo real.

## 0.5.216
- Adicionado botão "Atualizar vinculação" em Faturas para conciliar pagamentos pelo número do processo na descrição.
- A conciliação automática preserva vínculos existentes, não duplica associações e deixa casos ambíguos ou acima do valor da fatura para revisão.
- Rotina diária executa a conciliação após a importação, com horário padrão às 03:00 (America/Fortaleza); pode ser ajustado por AUTO_SYNC_HOUR.
