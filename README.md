# ORÇA+

Sistema Flask MVC + SQLAlchemy + MySQL para acompanhamento da execução orçamentária do IFRN.

## Esta versão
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

## API
A API do Portal é usada para diagnóstico e importação do campus selecionado. A aplicação aplica atraso configurável entre requisições (`API_REQUEST_DELAY`, padrão 1 segundo) para reduzir risco de bloqueio por excesso de chamadas.

A implementação do ORÇA+ usa a API do Portal da Transparência como fonte de ingestão. Arquivos CSV eventualmente usados em conferências externas não fazem parte do mecanismo de importação.

## Importação incremental

O ORÇA+ grava os documentos e o progresso da importação no MySQL. Depois da primeira carga, ao repetir um período, o sistema procura o último dia já processado por fase e consulta somente os dias posteriores. Assim, não é necessário baixar novamente todo o ano a cada execução.

A opção **Reprocessar período completo** ignora esse avanço e consulta novamente todo o intervalo selecionado. Ela deve ser usada quando houver necessidade de conferir alterações/correções históricas na fonte.

Durante a importação, o dashboard acompanha a tarefa em segundo plano e exibe percentual, data, fase, documentos e impactos processados. Os dados já salvos permanecem no banco mesmo se uma importação for interrompida por erro.

## Atualização automática diária
Após uma importação manual, a UG passa a fazer parte da atualização automática. Todos os dias às **00:01 (America/Fortaleza)** o ORÇA+ consulta somente o dia anterior e somente as UGs que já possuem histórico importado. Cada UG é processada separadamente. Se não houver dados novos, o dia é marcado como processado e nenhuma duplicação é criada.

Para desligar: `AUTO_SYNC_ENABLED=0`.
