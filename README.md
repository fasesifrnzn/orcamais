## Versão 0.5.151

- Nova página **Configurar contratos** com abas para cadastrar códigos gerenciais e associar fornecedores por listbox.
- Um código de contrato pode ter vários fornecedores associados.
- A página **Pagamentos** agrupa valores por código de contrato; ao abrir um contrato, o detalhamento mostra os fornecedores e ordens de pagamento.
- Cadastro e vínculos são persistidos no banco, por campus/UG e gestão.

# ORÇA+

**Versão atual: 0.5.154**

Sistema Flask MVC + SQLAlchemy + MySQL para acompanhamento da execução orçamentária do IFRN.

## Esta versão
- Projeção de despesas por contrato para 2027 e 2028, com valores de referência, estimativas mensais e reajuste anual configurável.
- Totalização separada entre realizado e projetado, respeitando os contratos exibidos após os filtros.
- Importação e consulta de **um campus por vez**.
- Período configurável; padrão 01/01/2026 a 31/12/2026.
- Não existe opção de consolidar todos os campi em uma única importação.
- Diagnóstico da API por data/fase para validar a chamada antes da importação.
- Cadastro de campi em `config/unidades_gestoras.json`.
- Campi sem UG própria ficam desabilitados para evitar misturar execução financeira de outra unidade.

## Banco
Crie previamente:
```sql
CREATE DATABASE IF NOT EXISTS orcamais CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```
Configure `.env` usando seu usuário MySQL.

## Execução
```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m database.create_db
python run.py
```

Abra `http://127.0.0.1:5000`.

## Fonte de dados
A importação normal do ORÇA+ usa os **Dados Abertos do Portal da Transparência**, por pacote mensal do conjunto de execução da despesa. A API permanece disponível somente para diagnósticos legados/avançados e não é utilizada pela rotina normal de importação dos dados mensais.

O arquivo mensal pode ser entregue pelo Portal com nomes como `202601_Despesas.csv`; o sistema identifica o CSV pelo conteúdo/nomenclatura do pacote, e não exige o nome `Despesas_Execucao.csv`.

## Importação incremental

O ORÇA+ grava os documentos e o progresso da importação no MySQL. Depois da primeira carga, ao repetir um período, o sistema procura o último dia já processado por fase e consulta somente os dias posteriores. Assim, não é necessário baixar novamente todo o ano a cada execução.

A opção **Reprocessar período completo** ignora esse avanço e consulta novamente todo o intervalo selecionado. Ela deve ser usada quando houver necessidade de conferir alterações/correções históricas na fonte.

Durante a importação, o dashboard acompanha a tarefa em segundo plano e exibe percentual, data, fase, documentos e impactos processados. Os dados já salvos permanecem no banco mesmo se uma importação for interrompida por erro.

## Atualização automática diária
Após uma importação manual, a UG passa a fazer parte da atualização automática. Todos os dias às **00:01 (America/Fortaleza)** o ORÇA+ consulta somente o dia anterior e somente as UGs que já possuem histórico importado. Cada UG é processada separadamente. Se não houver dados novos, o dia é marcado como processado e nenhuma duplicação é criada.

Para desligar: `AUTO_SYNC_ENABLED=0`.

### Histórico de empenhos — fonte oficial
A partir da 0.5.36, o fechamento mensal continua vindo de `despesas-execucao`, enquanto o valor atualizado dos empenhos é reconstruído a partir do arquivo oficial `Despesas_ItemEmpenhoHistorico.csv` do conjunto `Despesas` do Portal da Transparência. A API permanece fora do caminho normal de importação.


### 0.5.37 — Download dos Dados Abertos
O download do pacote de Despesas agora inicia uma sessão no Portal da Transparência e usa os cabeçalhos de navegador/referer exigidos pelo host de arquivos, com uma segunda tentativa pela variante `www` em caso de HTTP 403.


### Versão 0.5.38
O conjunto oficial de **Despesas** do Portal é diário (`AAAAMMDD`). O ORÇA+ usa o snapshot diário mais recente disponível para reconstruir o histórico de empenhos, enquanto a execução mensal continua usando `despesas-execucao`.


### 0.5.45 — fechamento único por competência

A execução mensal, os detalhamentos e a visão por ação usam a mesma seleção de `ExecucaoPortalMensal`, com fallback de gestão apenas por competência para bases legadas.

### 0.5.43 — fallback operacional
Se o host de Dados Abertos retornar 403/405 ou resetar a conexão, a importação passa automaticamente para a API oficial do Portal, com paginação, retry e retomada.


## Versão 0.5.66 — Acompanhamento de faturas

- Nova página **Faturas** para consultar documentos de liquidação por ano e fornecedor/descrição.
- Exibe competência (priorizando MM/AAAA encontrada na descrição), valor da fatura, processo administrativo extraído da descrição, pagamentos do exercício, RP pago e documentos de dedução/retenção identificados.
- Permite abrir detalhes dos pagamentos associados pelos empenhos impactados.
- A tela é de consulta e não altera dados importados. A associação por empenho pode não identificar individualmente cada fatura quando há várias faturas no mesmo empenho; conferir os documentos relacionados antes de tratar a diferença como dedução pendente.


## Login institucional SUAP/IFRN (0.5.114)

O acesso ao ORÇA+ passa a exigir sessão autenticada via SUAP, seguindo o fluxo OAuth2 Implicit/Public utilizado pelo ACHA.

1. Cadastre uma aplicação OAuth no SUAP com grant type **Implicit**, client type **Public** e algoritmo **No OIDC support**.
2. Cadastre como Redirect URI a URL pública exata do ORÇA+: `https://SEU-DOMINIO/login`.
3. Configure no ambiente do contêiner/Stack do Portainer:
   - `SUAP_CLIENT_ID`: Client ID emitido pelo SUAP;
   - `SUAP_REDIRECT_URI`: URL pública exata cadastrada, terminando em `/login`;
   - `SUAP_BASE_URL=https://suap.ifrn.edu.br`;
   - `SUAP_SCOPE=identificacao email documentos_pessoais`;
   - `SESSION_COOKIE_SECURE=1` quando servido por HTTPS.
4. Faça deploy com reconstrução da imagem, preservando `.env`, volumes e banco.
5. Acesse a raiz do ORÇA+; sem sessão, o usuário será direcionado a `/login`.

O token recebido no fragmento OAuth é removido do histórico do navegador e enviado ao servidor somente para validação em `GET /api/rh/meus-dados/`. O token não é persistido. O ORÇA+ guarda na sessão o nome, matrícula e username retornados pelo SUAP.

A autorização de pagamento nesta versão é um **registro de auditoria no ORÇA+ associado à identidade autenticada no SUAP**. Ela não executa uma operação de autorização dentro do SUAP. O vínculo do documento de pagamento continua sendo feito a partir dos documentos importados do SIAFI.


### Estrutura relacional de faturas (0.5.127)

O módulo utiliza `categorias` para o cadastro único dos códigos de contratos e `faturas` para os lançamentos. Cada fatura referencia `categorias.id` por `categoria_id`; o código textual do contrato não é duplicado na tabela de faturas. Na primeira inicialização, registros das tabelas legadas `contratos_gerenciais` e `faturas_cadastro` são migrados automaticamente. As tabelas legadas são preservadas como cópia de segurança.


## Versão 0.5.153 — referências e empenhos automáticos

- O cálculo padrão do valor de referência é a média dos totais mensais das faturas reais nos últimos 12 meses completos. Quando houver menos de 12 meses com lançamentos, a média considera somente os meses disponíveis.
- Também é possível selecionar o valor da última fatura real cadastrada como critério de referência.
- Para contratos sem referência manual, o sistema calcula e disponibiliza automaticamente a média dos últimos 12 meses para alimentar as estimativas.
- Ao associar um fornecedor a um contrato, os empenhos já importados desse fornecedor são vinculados automaticamente. Novos empenhos importados são sincronizados na consulta das configurações de contratos. Vínculos já atribuídos a outro contrato não são sobrescritos.


## Deploy e migrações automáticas (0.5.154)

O `docker-entrypoint.sh` executa automaticamente, nesta ordem, `python -m database.create_db`, `python -m database.migrate_startup` e somente depois inicia o Gunicorn. As migrações críticas também são executadas em `database/schema.py` logo após `db.create_all()` e antes de consultas ORM a contratos, evitando erro MySQL 1054 em bancos existentes. Não é necessário executar SQL manual no Portainer. Faça o deploy com reconstrução da imagem, mantendo o mesmo banco, volumes e variáveis de ambiente.


### Versão 0.5.159

A projeção de despesas passa a ser calculada por contrato, iniciando na competência posterior à última fatura real cadastrada. Meses anteriores ao primeiro lançamento real permanecem sem estimativa.


## Importação assistida de documentos de processos SUAP (0.5.163)

A tela de Faturas e Processos ganhou a opção **Importar do SUAP**. O módulo reutiliza a autenticação OAuth existente, guarda o access token criptografado no MySQL (não no cookie de sessão) e permite consultar documentos e analisar PDFs/XML após a configuração dos caminhos oficiais da API.

### Configuração obrigatória

No Portainer, mantenha `SECRET_KEY` como uma chave forte e estável (mínimo recomendado de 32 caracteres). O token OAuth é cifrado com uma chave derivada dela. Não altere `SECRET_KEY` depois de armazenar tokens; se alterar, os usuários deverão entrar novamente no SUAP.

Confirme os endpoints disponíveis em `https://suap.ifrn.edu.br/api/docs` com um usuário autorizado e configure no ambiente: `SUAP_API_BASE_URL`, `SUAP_PROCESS_LOOKUP_PATH`, `SUAP_PROCESS_DOCUMENTS_PATH` e `SUAP_DOCUMENT_DOWNLOAD_PATH`. Os caminhos aceitam `{numero}` e `{id}`. Não foram fixados endpoints presumidos porque a disponibilidade e os nomes dos recursos de processos/documentos precisam ser confirmados no Swagger autenticado do IFRN.

`SUAP_PROCESS_LOOKUP_PATH` deve retornar os metadados do processo; `SUAP_PROCESS_DOCUMENTS_PATH` deve retornar uma lista JSON de documentos; `SUAP_DOCUMENT_DOWNLOAD_PATH` deve retornar o conteúdo binário do documento. A resposta da listagem pode ser uma lista direta ou um objeto com `results`/`documentos`. Os itens devem expor um identificador em `id`, `pk`, `identificador` ou `documento_id`, e um nome em `nome`, `nome_arquivo`, `arquivo` ou `titulo`.

### Limitações desta primeira entrega

- O módulo consulta e analisa documentos, mas ainda não cadastra automaticamente faturas.
- PDF com texto pesquisável e XML têm extração inicial; OCR de PDF digitalizado e normalização de diferentes padrões NFS-e ficam para a etapa seguinte.
- A análise é uma prévia, não substitui a conferência humana.
- O usuário só consegue acessar processos e documentos que o SUAP autorizar para o token OAuth.
- O deploy executa a migração idempotente que cria `suap_tokens`.

### Teste inicial

Na tela de Faturas, clique em **Importar do SUAP**. O número de referência já vem preenchido com `23058.000123.2026-10`. Consulte e analise os documentos disponíveis. Se os endpoints ainda não estiverem configurados, a tela informará quais variáveis precisam ser preenchidas.

## Integração direta com a API do SUAP (0.5.170)

O ORÇA+ mantém o login institucional via OAuth2 e utiliza o token de acesso do usuário para consultar os recursos da API oficial do SUAP, sem executar um navegador Chromium separado.

A integração de processos e documentos depende da confirmação dos endpoints disponíveis no Swagger autenticado do IFRN. Configure no ambiente da Stack:

- `SUAP_API_BASE_URL`: base da API (padrão `https://suap.ifrn.edu.br`);
- `SUAP_PROCESS_LOOKUP_PATH`: caminho para consultar os metadados do processo; aceita `{numero}`;
- `SUAP_PROCESS_DOCUMENTS_PATH`: caminho para listar documentos do processo; aceita `{numero}`;
- `SUAP_DOCUMENT_DOWNLOAD_PATH`: caminho para baixar o documento; aceita `{id}`;
- `SUAP_API_TIMEOUT`: tempo limite das requisições, em segundos.

Os caminhos não são presumidos pelo sistema. Devem ser conferidos no Swagger autenticado do SUAP/IFRN e preenchidos com os recursos aos quais o usuário possui permissão.

O módulo analisa inicialmente PDFs com texto pesquisável e arquivos XML. PDFs digitalizados podem exigir OCR, e diferentes padrões de documentos fiscais precisam de validação. A análise é uma prévia para conferência humana; não cadastra faturas automaticamente.

**Alternativa operacional:** quando um processo ou documento não estiver disponível pela API, o usuário pode utilizar o fluxo de envio manual de documentos já disponível no ORÇA+. A retirada do serviço de navegador não altera o login OAuth nem os dados existentes no MySQL.


## Navegador SUAP integrado ao ORÇA+ (0.5.172 — versão de teste)

Esta versão incorpora Playwright e Chromium à mesma imagem/container Flask do ORÇA+, sem segundo serviço Docker, GHCR, Docker Hub ou VNC separado. A imagem-base oficial do Playwright já traz o Chromium e as bibliotecas de sistema necessárias; o build instala apenas as dependências Python do projeto.

Após o deploy, entre no ORÇA+ e abra `/suap/navegador`. Clique em **Iniciar / abrir SUAP**. A tela do Chromium é exibida no próprio ORÇA+; o usuário pode clicar na imagem e digitar nos campos para concluir manualmente o login institucional. O sistema não solicita nem armazena a senha SUAP.

O perfil do navegador é persistido no volume Docker `suap_browser_profile`, montado em `/app/data/suap-profile`. O navegador roda em modo headless e sua tela é apresentada por capturas de tela autenticadas. A navegação automatizada está restrita no serviço aos domínios `suap.ifrn.edu.br` e `portal.ifrn.edu.br`.

**Escopo desta versão de teste:** fornece uma sessão persistente e controlável para validar login e navegação manual assistida. Ainda não implementa a identificação automática dos controles da tela de processos, a pesquisa automática por número nem o download automático dos documentos. Essas etapas dependem de observar e validar o fluxo real do SUAP após a autenticação.
