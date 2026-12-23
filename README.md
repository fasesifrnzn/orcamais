ORÇA+ 0.5.227


## Deploy com migrações automáticas (0.5.218)

Na pasta do projeto (a mesma de `docker-compose.yml`), mantenha o `.env` já utilizado no ambiente e execute:

```bash
chmod +x deploy.sh
./deploy.sh
```

O script valida o Compose, reconstrói a imagem e recria somente `orcamais-app`. Não executa `down -v`, não remove volumes, não recria o banco e não sobrescreve o `.env`. No início do container, `docker-entrypoint.sh` executa `database.create_db` e `database.migrate_startup` antes de iniciar o Gunicorn. A migração verifica `faturas.pagamentos_automaticos`; se ausente, adiciona `JSON NULL`; se já existir, não altera a coluna.

Confira os logs de inicialização: devem indicar `[MIGRAÇÃO] faturas.pagamentos_automaticos: criada.` ou `já existe.`, seguidos da verificação final bem-sucedida.

## Versão 0.5.151

- Nova página **Configurar contratos** com abas para cadastrar códigos gerenciais e associar fornecedores por listbox.
- Um código de contrato pode ter vários fornecedores associados.
- A página **Pagamentos** agrupa valores por código de contrato; ao abrir um contrato, o detalhamento mostra os fornecedores e ordens de pagamento.
- Cadastro e vínculos são persistidos no banco, por campus/UG e gestão.

# ORÇA+

**Versão atual: 0.5.195**

Sistema Flask MVC + SQLAlchemy + MySQL para acompanhamento da execução orçamentária do IFRN.

## Esta versão
- Importação multicampi unificada ao mesmo fluxo da importação individual: Dados Abertos oficiais + documentos individuais pela API.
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

A API do SUAP do IFRN não disponibiliza endpoints para pesquisar processos administrativos e seus documentos. Por isso, a consulta é assistida: o ORÇA+ abre o SUAP em uma nova aba, copia o número informado e mantém a tela original aberta. A pesquisa do processo e a consulta dos documentos são realizadas manualmente na interface oficial do SUAP. Não configure endpoints fictícios de processos/documentos.

### Limitações desta primeira entrega

- O módulo consulta e analisa documentos, mas ainda não cadastra automaticamente faturas.
- PDF com texto pesquisável e XML têm extração inicial; OCR de PDF digitalizado e normalização de diferentes padrões NFS-e ficam para a etapa seguinte.
- A análise é uma prévia, não substitui a conferência humana.
- O usuário só consegue acessar processos e documentos que o SUAP autorizar para o token OAuth.
- O deploy executa a migração idempotente que cria `suap_tokens`.

### Teste inicial

Na tela de Faturas, clique em **Importar do SUAP**. O número de referência já vem preenchido com `23058.000123.2026-10`. Consulte e analise os documentos disponíveis. Se os endpoints ainda não estiverem configurados, a tela informará quais variáveis precisam ser preenchidas.

## Integração direta com a API do SUAP (0.5.174)

O ORÇA+ mantém o login institucional via OAuth2 e utiliza o token de acesso do usuário para consultar os recursos da API oficial do SUAP, sem executar um navegador Chromium separado.

A integração de processos e documentos depende da confirmação dos endpoints disponíveis no Swagger autenticado do IFRN. Configure no ambiente da Stack:

- `SUAP_API_BASE_URL`: base da API (padrão `https://suap.ifrn.edu.br`);
- `SUAP_API_TIMEOUT`: tempo limite das requisições, em segundos.

Os caminhos não são presumidos pelo sistema. Devem ser conferidos no Swagger autenticado do SUAP/IFRN e preenchidos com os recursos aos quais o usuário possui permissão.

O módulo analisa inicialmente PDFs com texto pesquisável e arquivos XML. PDFs digitalizados podem exigir OCR, e diferentes padrões de documentos fiscais precisam de validação. A análise é uma prévia para conferência humana; não cadastra faturas automaticamente.

**Alternativa operacional:** quando um processo ou documento não estiver disponível pela API, o usuário pode utilizar o fluxo de envio manual de documentos já disponível no ORÇA+. A retirada do serviço de navegador não altera o login OAuth nem os dados existentes no MySQL.


## Leitura experimental de processos SUAP (0.5.188)
A pasta `extensao_suap` contém uma extensão Manifest V3 para Edge/Chrome. Consulte `extensao_suap/INSTALACAO.md`. A leitura é feita no navegador autenticado e apresenta uma prévia; não grava dados automaticamente.

### Conciliação automática de faturas (0.5.216)
A tela Faturas possui o botão **Atualizar vinculação**, que processa o ano selecionado e procura o número do processo na descrição dos pagamentos SIAFI. A rotina diária executa a mesma conciliação após a importação, por padrão às 03:00 no fuso `America/Fortaleza` (ajustável por `AUTO_SYNC_HOUR`). Pagamentos já vinculados não são movidos; processos ambíguos e pagamentos que excedam o saldo da fatura ficam para revisão manual.


### Conciliação de notas fiscais com identificadores longos (0.5.228)
A rotina de atualização reconhece números de NF/instrumento de cobrança com até 20 dígitos. Isso inclui NF-e de 13 dígitos em descrições de recolhimento de ISS e em instrumentos de cobrança. O número completo é comparado, sem truncamento. A associação continua condicionada à identificação única da fatura, proximidade temporal e saldo disponível.


## Versão 0.5.231

Esta versão corrige a consistência de valores de pagamentos vinculados. Quando os impactos financeiros não existem ou estão todos zerados, o valor do documento SIAFI é apresentado como referência operacional e marcado como não confirmado por impactos. O mesmo cálculo é usado no seletor e na validação de alocação. A listagem de faturas diferencia liquidações SIAFI de cadastros manuais/importados, melhora a extração do processo e sinaliza possíveis duplicidades entre origens para conferência humana; não exclui registros automaticamente. O tooltip de descrição dos pagamentos passa a ser renderizado fora da área rolável do modal.


## Importação por colagem do Excel (0.5.235)
A importação aceita cabeçalhos reconhecidos por nomes alternativos e também linhas de dados copiadas sem a linha de cabeçalho, inferindo mês, ano e valor pelo conteúdo. Recomenda-se copiar as colunas originais da aba PAGAMENTOS e conferir a prévia antes de confirmar.
