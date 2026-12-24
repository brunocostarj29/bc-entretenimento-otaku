# BC_Staff — chatbot oficial do Telegram

A **BC_Staff** é a assistente oficial do BC Entretenimento Otaku. Seu objetivo é orientar visitantes e encaminhá-los às páginas principais do site.

## Menu

- **🌐 Acessar o site** → https://bcentretenimentootaku.com.br/
- **✨ Conheça o projeto** → https://bcentretenimentootaku.com.br/sobre/
- **📰 Últimos Artigos** → https://bcentretenimentootaku.com.br/artigos/
- **🛟 Ajuda** → apresenta instruções de navegação e os links principais.

## Comandos

- `/start` — apresenta a BC_Staff e abre o menu principal.
- `/ajuda` — mostra a central de ajuda.

## Criar a conta do bot no Telegram

1. Abra o Telegram e procure por **@BotFather**, a conta oficial de criação de bots.
2. Envie `/newbot`.
3. Quando solicitado o nome de exibição, informe **BC_Staff**.
4. Para o username, escolha um identificador disponível que termine em `bot`, por exemplo `BC_Staff_bot`. O Telegram exige esse sufixo no username; o nome visível pode continuar sendo **BC_Staff**.
5. Copie o token gerado pelo BotFather e guarde-o em segredo.

## Hospedagem no Render

1. Faça merge do Pull Request deste projeto para a branch principal.
2. No Render, crie um serviço do tipo **Background Worker** conectado ao repositório.
3. Configure a raiz do projeto como `telegram-bot`.
4. Use `pip install -r requirements.txt` como comando de build e `python bot.py` como comando de inicialização.
5. Cadastre `TELEGRAM_BOT_TOKEN` como variável secreta e `SITE_URL` como `https://bcentretenimentootaku.com.br`.
6. Inicie o deploy e confira os logs para confirmar que aparece “BC_Staff iniciado”.

O arquivo `render.yaml` contém essa configuração como Blueprint. O serviço de worker do Render pode exigir plano pago; confira os preços e limites atuais antes de publicar.

## Segurança

- Nunca coloque o token do BotFather no código, no Git ou em mensagens públicas.
- Se o token vazar, revogue-o pelo BotFather e gere outro.
- A BC_Staff não coleta dados, não cadastra usuários e não envia mensagens promocionais automáticas. Ela apenas responde aos comandos e fornece os links do site.
