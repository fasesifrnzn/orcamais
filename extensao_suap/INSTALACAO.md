# Extensão ORÇA+ – Leitor SUAP (teste)

## Requisitos
- Microsoft Edge ou Google Chrome.
- Usuário autenticado no SUAP no mesmo perfil do navegador.
- ORÇA+ acessado por `https://orcamais.fases.site`.

## Instalação
1. Extraia o ZIP do ORÇA+.
2. Abra `edge://extensions` (Edge) ou `chrome://extensions` (Chrome).
3. Ative **Modo do desenvolvedor**.
4. Clique em **Carregar sem compactação**.
5. Selecione a pasta `extensao_suap` extraída do projeto.
6. Mantenha a extensão ativada.

## Teste no ORÇA+
1. Entre no SUAP e confirme que está autenticado no mesmo navegador.
2. Abra o ORÇA+ e entre em **Controle de faturas**.
3. Abra o modal **Importar documentos do SUAP**.
4. Cole um link direto, por exemplo `https://suap.ifrn.edu.br/processo_eletronico/processo/500613/`.
5. Clique em **Ler processo**.
6. A extensão abrirá o processo em outra aba, lerá o HTML e devolverá uma prévia ao próprio modal do ORÇA+.
7. Confira os dados. Esta versão de teste não grava informações no banco.

## Diagnóstico
- Se aparecer "A extensão não respondeu", confirme que a extensão está ativa e recarregue a página do ORÇA+ depois de instalá-la.
- Se a aba do SUAP abrir no login, autentique-se e repita a leitura.
- A aba do processo fica aberta para inspeção.

## Privacidade e limites
- A extensão só injeta scripts no domínio do SUAP e no domínio do ORÇA+.
- Não lê nem armazena senha, cookies ou tokens.
- Lê o DOM que o SUAP entrega ao navegador autenticado.
- A extração inicial é genérica: metadados, tabelas, texto e links candidatos a documentos. Os seletores específicos serão refinados com o HTML real do processo.
