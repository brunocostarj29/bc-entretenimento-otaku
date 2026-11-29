# BC Entretenimento Otaku

Site estático publicado no Cloudflare Pages. A rotina em `scripts/sync_wordpress.py` consulta as postagens públicas do WordPress.com e importa novos artigos para o site.

## Como funciona

- A rotina verifica o WordPress a cada 30 minutos e também pode ser executada manualmente em **Ações** no GitHub.
- Cada novo artigo recebe uma página no estilo do site, aparece na página inicial e no arquivo de artigos, entra na busca e é incluído no sitemap.
- O fluxo registra as páginas importadas no repositório e publica a nova versão no Cloudflare Pages.
- A importação automática considera artigos publicados depois de 29/11/2026, para não importar o acervo histórico inteiro de uma vez.

## Configuração necessária no GitHub

Em **Configurações → Segredos e variáveis → Ações**, adicione estes segredos do repositório:

- `CLOUDFLARE_ACCOUNT_ID`: identificador da conta Cloudflare.
- `CLOUDFLARE_API_TOKEN`: token de API com permissão para publicar no Cloudflare Pages.

Depois, em **Ações**, execute uma vez o fluxo **Sincronizar WordPress e publicar**. A partir daí, novas postagens publicadas no WordPress serão verificadas a cada 30 minutos.

O token fica guardado como segredo do GitHub. Não o adicione aos arquivos do repositório nem compartilhe em conversas.

O nome do projeto Pages configurado no fluxo é `bc-entretenimento-otaku`. Se o nome no painel Cloudflare for diferente, atualize o argumento `--project-name` em `.github/workflows/sync-wordpress.yml`.

O acesso de leitura à API pública do WordPress não exige senha. O endereço padrão usa a API pública do WordPress.com pelo subdomínio oficial `bcentretenimentootakubr.wordpress.com`, conforme o tipo de site; ele fica em `WP_API_URL` dentro de `scripts/sync_wordpress.py`.
