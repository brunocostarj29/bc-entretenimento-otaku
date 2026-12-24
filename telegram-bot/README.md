# Chatbot Telegram — BC Entretenimento Otaku

Bot em Python para apresentar o site, listar artigos e enviar automaticamente novas publicações do WordPress.com aos leitores que iniciarem uma conversa e aceitarem receber avisos.

## Recursos

- Menu interativo com acesso ao site, últimos artigos, inscrição e ajuda.
- Inscrição voluntária pelo comando `/start` ou botão “Receber novidades”.
- Cancelamento imediato pelo comando `/parar`.
- Consulta dos últimos artigos pela API pública do WordPress.
- Verificação automática de novas publicações (10 minutos por padrão).
- Envio de capa do site, título, resumo e link do artigo.
- Comandos administrativos `/stats` e `/divulgar`.
- Banco SQLite persistente para inscritos e artigos já processados.

O bot utiliza o site estático publicado em https://bcentretenimentootaku.com.br e a API pública do WordPress em https://bcentretenimentootakubr.wordpress.com/.

## 1. Criar o bot no Telegram

1. Abra o Telegram e procure por **@BotFather** (confira se é a conta oficial verificada).
2. Envie `/newbot`, escolha o nome e o username do bot.
3. Copie o token fornecido. Trate-o como senha: não o publique no GitHub.
4. Para obter seu ID numérico do Telegram, converse com um bot confiável de consulta de ID ou use temporariamente um comando de diagnóstico privado. Configure esse número em `ADMIN_IDS`.

## 2. Hospedar no Render

1. Crie uma conta em https://render.com/ e conecte sua conta GitHub.
2. Importe o repositório `bc-entretenimento-otaku`.
3. Selecione o arquivo de configuração existente `telegram-bot/render.yaml` (Blueprint).
4. No serviço criado, configure as variáveis secretas:
   - `TELEGRAM_BOT_TOKEN`: token do BotFather.
   - `ADMIN_IDS`: seu ID numérico do Telegram.
5. Faça o deploy e confira os logs. O processo deve informar que o bot iniciou e está consultando o WordPress.

O serviço usa um disco persistente para conservar a lista de inscritos e evitar republicar o mesmo artigo após reinicializações. Hospedagem com disco persistente pode exigir plano pago no Render; confira os preços e limites atuais antes de ativar.

## 3. Executar localmente

Requer Python 3.11 ou superior.

```bash
cd telegram-bot
python -m venv .venv
# Windows:
.venv\\Scripts\\activate
# Linux/macOS:
source .venv/bin/activate
pip install -r requirements.txt
```

Copie `.env.example` para `.env`, preencha o token e os IDs administrativos e carregue as variáveis no ambiente antes de iniciar:

```bash
python bot.py
```

Nunca faça commit do arquivo `.env`.

## Comandos

| Comando | Quem pode usar | Ação |
|---|---|---|
| `/start` | Todos | Abre o menu e ativa avisos |
| `/ultimos` | Todos | Envia os cinco artigos mais recentes |
| `/parar` | Todos | Cancela avisos automáticos |
| `/ajuda` | Todos | Mostra instruções |
| `/stats` | Administradores | Mostra total de inscritos ativos |
| `/divulgar texto` | Administradores | Envia uma divulgação aos inscritos |

Mensagens de divulgação via `/divulgar` aceitam formatação HTML do Telegram. Use apenas links e conteúdo legítimos.

## Observações

- O Telegram exige que a pessoa abra o bot e envie `/start` antes que ele possa enviar mensagens privadas. O bot não adiciona pessoas sem consentimento.
- Se a capa local de um artigo não estiver disponível, o Telegram poderá rejeitar a foto; nesse caso, a falha fica registrada no log. O endereço das capas segue `/assets/images/covers/{slug}.png`.
- O bot consulta até 20 publicações mais recentes por ciclo. O banco SQLite registra os IDs processados para impedir duplicidade.
- O bot não precisa de senha do WordPress: a API usada é pública e somente de leitura.
- Não coloque tokens, IDs privados ou credenciais em arquivos versionados.
