# Extensão ORÇA+ – Leitor SUAP (teste)

## Requisitos
- Microsoft Edge ou Google Chrome.
- Usuário autenticado no SUAP no mesmo perfil do navegador.
- ORÇA+ acessado por `https://orcamais.fases.site`.

## Instalação manual (modo desenvolvedor)
1. Extraia o ZIP do ORÇA+.
2. Abra `edge://extensions` (Edge) ou `chrome://extensions` (Chrome).
3. Ative **Modo do desenvolvedor**.
4. Clique em **Carregar sem compactação**.
5. Selecione a pasta `extensao_suap` que acompanha o projeto.
6. Mantenha a extensão ativada.

## Teste
1. Entre no SUAP e confirme que está autenticado.
2. Abra o ORÇA+ e vá a **Processos** > **Adicionar processo**.
3. Cole um link direto, por exemplo `https://suap.ifrn.edu.br/processo_eletronico/processo/500613/`.
4. Clique em **Ler processo**.
5. A extensão abrirá o processo em outra aba, lerá o HTML visível e retornará uma prévia ao ORÇA+.
6. Confira os dados. A leitura não salva automaticamente no banco.

## Privacidade e limites
- A extensão só injeta scripts no domínio `suap.ifrn.edu.br` e no domínio do ORÇA+.
- Não lê nem armazena senha, cookies ou tokens.
- Lê o DOM que o SUAP entrega ao navegador autenticado.
- A primeira versão retorna metadados genéricos, tabelas, texto e links candidatos a documentos. Os campos específicos serão refinados após avaliarmos o HTML real do processo 500613.
- Se o SUAP redirecionar para login, autentique-se e repita a leitura.
