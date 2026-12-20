# BC Entretenimento Otaku

Site estático publicado no Cloudflare Pages. A rotina em `scripts/sync_wordpress.py` consulta os artigos públicos do WordPress.com e mantém as páginas estáticas atualizadas.

## Guia editorial

O prompt reutilizável para pesquisar, redigir, revisar e preparar novos artigos sobre animes está em [`docs/prompt-artigos-anime.md`](docs/prompt-artigos-anime.md). Ele inclui a identidade visual aprovada de rascunho de mangá desenhado à mão e orientações de SEO, fontes e direitos de uso das imagens.

## Como funciona

- A rotina verifica o WordPress a cada 30 minutos e também pode ser executada manualmente em **Ações** no GitHub.
- Artigos novos publicados são criados no site estático.
- Artigos existentes são atualizados quando a data de modificação no WordPress é mais recente que a versão sincronizada.
- Títulos, conteúdo, resumos, descrição SEO personalizada (quando disponível), data de atualização, cartões de artigos, página inicial e sitemap são sincronizados.
- O script preserva a imagem de capa local já cadastrada para artigos existentes, evitando substituir imagens personalizadas durante a sincronização textual.
- O fluxo registra as alterações no repositório e publica a nova versão no Cloudflare Pages quando os segredos de publicação estão configurados.
- A sincronização não apaga páginas estáticas quando um artigo deixa de estar publicado no WordPress. Remoções e mudanças de slug exigem tratamento manual para proteger URLs existentes.

## Configuração necessária no GitHub

Em **Configurações → Segredos e variáveis → Ações**, adicione estes segredos do repositório:

- `CLOUDFLARE_ACCOUNT_ID`: identificador da conta Cloudflare.
- `CLOUDFLARE_API_TOKEN`: token de API com permissão para publicar no Cloudflare Pages.

A partir daí, as verificações automáticas ocorrem a cada 30 minutos. Também é possível abrir **Ações → Sincronizar WordPress e publicar → Executar fluxo de trabalho** para executar manualmente.

O token fica guardado como segredo do GitHub. Não o adicione aos arquivos do repositório nem compartilhe em conversas.

O nome do projeto Pages configurado no fluxo é `bc-entretenimento-otaku`. Se o nome no painel Cloudflare for diferente, atualize o argumento `--project-name` em `.github/workflows/sync-wordpress.yml`.

O acesso de leitura à API pública do WordPress não exige senha. O endereço padrão usa a API pública do WordPress.com pelo subdomínio oficial `bcentretenimentootakubr.wordpress.com`, conforme definido em `WP_API_URL` dentro de `scripts/sync_wordpress.py`.


Nota de manutenção: capas externas foram desativadas; o site utiliza novamente os arquivos editoriais locais.

A sincronização também baixa as imagens inseridas nos artigos do WordPress, valida os arquivos e converte as referências para caminhos locais antes dos testes e da publicação.


## Imagens editoriais

O artigo de Hajime no Ippo preserva a imagem de capa e todas as imagens inseridas no conteúdo do artigo durante a sincronização.
