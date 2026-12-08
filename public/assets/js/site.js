(()=>{'use strict';
const menu=document.querySelector('.nav-toggle');const nav=document.querySelector('.primary-nav');
document.addEventListener('error',e=>{const img=e.target;if(img instanceof HTMLImageElement&&!img.dataset.fallback){img.dataset.fallback='1';img.src='/assets/images/placeholder.svg';}},true);
if(menu&&nav){menu.addEventListener('click',()=>{const open=nav.classList.toggle('is-open');menu.setAttribute('aria-expanded',String(open));});}
const year=document.getElementById('year');if(year)year.textContent=new Date().getFullYear();
const data=Array.isArray(window.BC_POSTS)?window.BC_POSTS:[];
const form=document.getElementById('search-page-form');const field=document.getElementById('search-page-q');const results=document.getElementById('search-results');const status=document.getElementById('search-status');
function esc(s){return String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
function item(p){const img=p.hero_local||'/assets/images/placeholder.svg';return `<article class="post-card"><a class="post-card__image" href="/artigos/${encodeURIComponent(p.slug)}/"><img src="${esc(img)}" alt="${esc(p.image_alt||p.title)}" loading="lazy" decoding="async"><span class="post-card__tag">${esc((p.tags||['Anime'])[0])}</span></a><div class="post-card__body"><p class="eyebrow">${esc(p.date_display||'')} · ${Number(p.read_minutes)||1} min de leitura</p><h3><a href="/artigos/${encodeURIComponent(p.slug)}/">${esc(p.title)}</a></h3><p>${esc(p.excerpt||'')}</p><a class="text-link" href="/artigos/${encodeURIComponent(p.slug)}/">Continuar lendo ↗</a></div></article>`;}
function search(q){if(!results||!status)return;const term=(q||'').trim().toLocaleLowerCase('pt-BR');if(!term){status.textContent='Digite um título, anime, personagem ou tema para pesquisar.';results.innerHTML='';return;}const found=data.filter(p=>[p.title,p.excerpt,...(p.tags||[])].join(' ').toLocaleLowerCase('pt-BR').includes(term));status.textContent=found.length?`${found.length} resultado(s) para “${q}”.`:`Nenhum resultado para “${q}”.`;results.innerHTML=found.map(item).join('');}
if(form&&field){const q=new URLSearchParams(location.search).get('q')||'';field.value=q;search(q);form.addEventListener('submit',e=>{e.preventDefault();const u=new URL(location.href);u.searchParams.set('q',field.value);history.replaceState({},'',u);search(field.value);});}
const archiveSearch=new URLSearchParams(location.search).get('tag');if(archiveSearch){const grid=document.querySelector('.archive-section .post-grid');if(grid){const normalize=s=>String(s||'').normalize('NFD').replace(/[\\u0300-\\u036f]/g,'').toLocaleLowerCase('pt-BR').replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,'');const needle=normalize(archiveSearch);const aliases={'the-eminence-in-shadow':[],'tanjirokamado':['kimetsu-no-yaiba'],'sousounofrieren':['frieren-beyond-journeys-end-anime'],'shadow-garden':[],'personagens-hunter-x-hunter':['hunter-x-hunter'],'personagens-de-nanatsu-no-taizai':['nanatsu-no-taizai'],'jujutsu-kaisen-personagens':['jujutsu-kaisen'],'joseph-joestar':['jojos-stardust-crusaders'],'hakufu-sonsaku':['ikkitousen-battle-vixens'],'fantasia-sombria':['mahou-shoujo-madoka-magica','nanatsu-no-taizai','frieren-beyond-journeys-end-anime'],'aki-hayakawa':['chainsaw-man'],'anime':['*'],'anime-ikkitosen':['ikkitousen-battle-vixens'],'anime-kaiju-no-8':['kaiju-no-8-anime'],'animeshonen':['chainsaw-man','kimetsu-no-yaiba','shingeki-no-kyojin-guia-completo','hunter-x-hunter','jujutsu-kaisen','nanatsu-no-taizai','one-punch-man'],'dekin-no-mogura':['dekin-no-mogura'],'demonslayer':['kimetsu-no-yaiba'],'ergoproxy':['ergo-proxy-anime']};const targets=aliases[needle];let found=targets?data.filter(p=>targets.includes('*')||targets.includes(p.slug)):data.filter(p=>(p.tags||[]).some(t=>normalize(t)===needle||normalize(t).includes(needle)));const matched=found.length>0;if(!matched)found=data;grid.innerHTML=found.map(item).join('');const status=grid.parentElement.querySelector('.section-heading h2');if(status)status.textContent=matched?`${found.length} publicação(ões) relacionadas à etiqueta`:'Acervo completo de artigos';if(!matched){const note=document.createElement('p');note.className='search-status';note.textContent='Essa etiqueta veio de um endereço antigo e não possui uma página própria no acervo atual. Exibimos os artigos disponíveis para você continuar navegando.';grid.before(note);}}}

const articleHeader=document.querySelector('.article-header');
if(articleHeader&&!document.querySelector('.article-share')){
 const title=articleHeader.querySelector('h1')?.textContent?.trim()||document.title;
 const canonical=document.querySelector('link[rel="canonical"]')?.href||location.href;
 const encodedUrl=encodeURIComponent(canonical);
 const encodedTitle=encodeURIComponent(title);
 const share=document.createElement('section');
 share.className='article-share';
 share.setAttribute('aria-label','Compartilhe este artigo');
 const heading=document.createElement('span');
 heading.className='article-share__title';
 heading.textContent='Compartilhe este artigo';
 const links=document.createElement('div');
 links.className='article-share__links';
 const options=[
  ['Facebook','https://www.facebook.com/sharer/sharer.php?u='+encodedUrl],
  ['X','https://twitter.com/intent/tweet?text='+encodedTitle+'&url='+encodedUrl],
  ['Threads','https://www.threads.net/intent/post?text='+encodedTitle+'%20'+encodedUrl],
  ['Reddit','https://www.reddit.com/submit?url='+encodedUrl+'&title='+encodedTitle],
  ['WhatsApp','https://api.whatsapp.com/send?text='+encodedTitle+'%20'+encodedUrl]
 ];
 options.forEach(([label,href])=>{
  const link=document.createElement('a');
  link.className='share-button';
  link.href=href;
  link.target='_blank';
  link.rel='noopener noreferrer';
  link.textContent=label;
  links.append(link);
 });
 if(typeof navigator.share==='function'){
  const native=document.createElement('button');
  native.className='share-button share-button--primary';
  native.type='button';
  native.textContent='Mais opções';
  native.addEventListener('click',()=>navigator.share({title:title,text:title,url:canonical}).catch(()=>{}));
  links.append(native);
 }
 const copy=document.createElement('button');
 copy.className='share-button';
 copy.type='button';
 copy.textContent='Copiar link';
 copy.addEventListener('click',async()=>{
  try{
   await navigator.clipboard.writeText(canonical);
   copy.textContent='Link copiado!';
  }catch(error){
   window.prompt('Copie o endereço desta postagem:',canonical);
  }
 });
 links.append(copy);
 share.append(heading,links);
 articleHeader.after(share);
}
const siteFooter=document.querySelector('.site-footer');
const footerBottom=siteFooter?.querySelector('.footer-bottom');
if(siteFooter&&footerBottom&&!siteFooter.querySelector('.footer-social')){
 const social=document.createElement('div');
 social.className='footer-social';
 social.innerHTML='<div class="container footer-social__inner"><span class="footer-social__title">ACOMPANHE NAS REDES</span><nav class="footer-social__links" aria-label="Redes sociais do BC Entretenimento Otaku"><a href="https://www.facebook.com/bcentretenimentootaku" target="_blank" rel="noopener noreferrer">Facebook</a><a href="https://www.instagram.com/bc_entretenimentootaku/" target="_blank" rel="noopener noreferrer">Instagram</a><a href="https://www.threads.com/@bc_entretenimentootaku" target="_blank" rel="noopener noreferrer">Threads</a><a href="https://x.com/bcpain_otaku" target="_blank" rel="noopener noreferrer">X</a><a href="https://www.reddit.com/user/bcpain_otaku/" target="_blank" rel="noopener noreferrer">Reddit</a></nav></div>';
 footerBottom.before(social);
}

})();