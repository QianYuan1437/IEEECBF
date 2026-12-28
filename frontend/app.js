'use strict';

const $ = id => document.getElementById(id);
const esc = text => String(text ?? '').replace(/[&<>"']/g, ch =>
  ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[ch]));
const paths = {
  bookmark:'M6 3h12v18l-6-4-6 4z',
  github:'M9 22v-4c-4 1-4-2-6-2m12 6v-4c0-1-.2-1.6-.8-2 3.7-.4 6.8-2 6.8-7a5 5 0 0 0-1.5-3.6A5 5 0 0 0 19 2s-1.6-.3-4.5 1.6a14 14 0 0 0-5 0C6.6 1.7 5 2 5 2a5 5 0 0 0-.5 3.4A5 5 0 0 0 3 9c0 5 3.1 6.6 6.8 7-.6.4-.8 1-.8 2',
  search:'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0Zm-2 5 6 6',
  list:'M4 5h1m4 0h11M4 12h1m4 0h11M4 19h1m4 0h11',
  reset:'M4 11a8 8 0 1 1 2 7M4 5v6h6',
  grid:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  file:'M5 2h9l5 5v15H5zM14 2v6h5M8 12h8M8 16h6',
  focus:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0Zm-5 0a4 4 0 1 1-8 0 4 4 0 1 1 8 0Z',
  chart:'M4 20V10m6 10V5m6 15v-7m5 7H2',
  award:'M19 9a7 7 0 1 1-14 0 7 7 0 1 1 14 0ZM8 15l-1 7 5-3 5 3-1-7',
  people:'M15 21v-2a6 5 0 0 0-12 0v2m10-14a4 4 0 1 1-8 0 4 4 0 1 1 8 0Zm4-3a4 4 0 0 1 0 7m1 4q4 1 4 6',
  calendar:'M4 5h16v16H4zM4 10h16M8 3v4m8-4v4M8 14h1m4 0h1m-6 3h1',
  book:'M12 6q-5-3-10-2v15q5-1 10 2 5-3 10-2V4q-5-1-10 2v15',
  arrow:'M5 19 19 5M6 5h13v13',
  down:'m6 9 6 6 6-6'
};
const icon = key => `<svg aria-hidden="true" class="icon" viewBox="0 0 24 24"><path d="${paths[key]}"/></svg>`;
document.querySelectorAll('[data-icon]').forEach(el => el.insertAdjacentHTML('afterbegin',icon(el.dataset.icon)));

function drawFigure() {
  // Contours of a safe set and a trajectory tangent to its boundary.
  let curves = '';
  for(let n=-20;n<=26;n++){
    const y = n*7;
    curves += `<path d="M0 ${152+y} C155 ${45+y*1.7} 195 ${230+y*.55} 326 ${92+y}
      S520 ${75+y*1.65} 625 ${-26+y*1.35}" fill="none" stroke="${n===0?'#68f2de':'#65caff'}"
      stroke-width="${n===0?1.9:.75}" opacity="${n===0?.95:.44-Math.abs(n)*.011}"/>`;
  }
  $('figure').innerHTML = `<defs><pattern id="grid" width="18" height="18" patternUnits="userSpaceOnUse">
    <circle cx="1" cy="1" r=".8" fill="#acd9ff" opacity=".4"/></pattern></defs>
    <rect width="100%" height="100%" fill="url(#grid)"/>${curves}
    <path d="M150 51 Q246 176 326 92 T502 79" stroke="white" stroke-width="1.4" stroke-dasharray="5 5" fill="none"/>
    <circle cx="326" cy="92" r="11" fill="#60eade" opacity=".3"/><circle cx="326" cy="92" r="4" fill="white"/>
    <path d="m496 69 7 11-13-2" fill="white"/>
    <text x="343" y="109" fill="#c5fffa" font-family="Georgia" font-size="15" font-style="italic">h(x) = 0</text>`;
}
drawFigure();

const sections = {
  all:['全部论文','grid'], arxiv:['arXiv 预印本','file'], published:['近期刊会论文','book'], latest:['PTC 专题','focus'],
  high_cited:['IEEE 高引 · 30+','chart'], high_citation:['百引论文 · 100+','award'],
  authors:['作者索引','people'], conferences:['刊会索引','calendar'], related:['扩展阅读','book']
};
const local = !$('collection').textContent;
const storageKey = 'ieeecbf.saved.v1';
const size = 15;
const params = new URLSearchParams(location.search);
let active = Object.hasOwn(sections,params.get('view')) || params.get('view')==='saved' ? params.get('view') : 'all';
let page = Math.max(1,parseInt(params.get('page'),10)||1);
let data, papers, results, remote=[], saved=new Map();
try {
  saved = new Map(JSON.parse(localStorage.getItem(storageKey)||'[]'));
} catch { /* Storage can be unavailable in a private window. */ }

function note(message) {
  $('notice').textContent = message;
  $('notice').hidden = !message;
}

function indexPaper(p) {
  const id=p.arxivId ? 'arxiv:'+p.arxivId.replace(/v\d+$/i,'') : (p.paperId || p.doi || p.url);
  const text = [p.title,...p.authors,p.abstract,p.venueLabel,p.venue,p.journal,p.arxivId,p.doi,
                ...p.subjects,...(p.aliases||[])].join(' ').toLowerCase();
  return {p,id,text};
}

function inSection(p, source) {
  if(source==='all') return p.sources.length>0;
  if(source==='related') return !p.sources.length;
  if(source==='authors'||source==='conferences'){
    const field = $('kind').value ? (source==='authors'?'relatedAuthors':'relatedConferences') : source+'Index';
    return p[field].length && (!$('group').value || p[field].includes($('group').value));
  }
  return p.sources.includes(source);
}

function options(id, label, values, selected='') {
  const el=$(id);
  el.replaceChildren(new Option(label,''));
  for(const entry of values){
    const [value,name]=Array.isArray(entry)?entry:[entry,entry];
    el.add(new Option(name,value));
  }
  if([...el.options].some(o=>o.value===selected)) el.value=selected;
}

// Keep the selects as the value source for filters, deep links and resets.
function setupPickers(){
  const panel=$('picker'), list=$('choices'), field=$('findChoice');
  const controls=[];
  let current, cursor, focusTarget, menuHeight;
  function sync(){
    for(const {select,button} of controls){
      const text=select.selectedOptions[0]?.text || select.options[0]?.text || '';
      button.hidden=select.hidden;
      button.firstElementChild.textContent=text;
      button.title=text;
      button.setAttribute('aria-label',select.getAttribute('aria-label')+'，'+text);
      button.classList.toggle('active',!!select.value && select.id!=='sort');
    }
  }
  function close(restore=true){
    if(!current) return;
    const {button}=current;
    current=null;
    button.setAttribute('aria-expanded','false');
    focusTarget.removeAttribute('aria-activedescendant');
    panel.hidden=true;
    if(restore) button.focus({preventScroll:true});
  }
  function position(){
    if(!current) return;
    const rect=current.button.getBoundingClientRect();
    const viewport=window.visualViewport;
    const top=viewport?.offsetTop||0, bottom=top+(viewport?.height||innerHeight);
    const left=viewport?.offsetLeft||0, right=left+(viewport?.width||document.documentElement.clientWidth);
    const editing=document.activeElement===field;
    if(!editing && (rect.bottom<top || rect.top>bottom)) return close(false);
    const width=Math.min(right-left-24,Math.max(rect.width,current.width));
    panel.style.width=width+'px';
    panel.style.left=Math.max(left+12,Math.min(rect.left,right-width-12))+'px';
    const below=bottom-rect.bottom-18, above=rect.top-top-18;
    // Keep the search field stationary when filtering an upward-opening list.
    if(!field.value) menuHeight=Math.min(list.scrollHeight+panel.offsetHeight-list.clientHeight,360);
    const flip=below<Math.min(menuHeight,260) && above>below;
    const space=Math.max(0,Math.min(360,bottom-top-24,flip?above:below));
    panel.style.maxHeight=space+'px';
    panel.style.height=flip && !field.parentElement.hidden?Math.min(space,menuHeight)+'px':'';
    const y=flip?rect.top-6-panel.offsetHeight:rect.bottom+6;
    panel.style.top=Math.max(top+12,Math.min(y,bottom-panel.offsetHeight-12))+'px';
  }
  function highlight(item){
    cursor?.classList.remove('cursor');
    cursor=item;
    if(!item) return focusTarget.removeAttribute('aria-activedescendant');
    item.classList.add('cursor');
    focusTarget.setAttribute('aria-activedescendant',item.id);
    item.scrollIntoView({block:'nearest'});
  }
  function populate(){
    const query=field.value.trim().toLowerCase();
    const rows=[];
    for(const option of current.select.options){
      if(!option.text.toLowerCase().includes(query)) continue;
      const row=document.createElement('div');
      row.id='choice-'+option.index;
      row.dataset.index=option.index;
      row.setAttribute('role','option');
      row.setAttribute('aria-selected',option.selected);
      row.textContent=option.text;
      rows.push(row);
    }
    list.replaceChildren(...rows);
    $('noChoices').hidden=rows.length!==0;
    list.scrollTop=0;
    position();
    if(current) highlight(list.querySelector('[aria-selected=true]')||rows[0]);
  }
  function open(control){
    close(false);
    current=control;
    const {select,button}=control;
    const label=select.getAttribute('aria-label');
    const searchable=['venue','group','subject'].includes(select.id) && select.length>10;
    field.parentElement.hidden=!searchable;
    field.value='';
    field.placeholder=select.id==='group'?(active==='authors'?'搜索作者':'搜索刊会分组'):'搜索'+label;
    field.setAttribute('aria-label',field.placeholder);
    list.setAttribute('aria-label',label);
    focusTarget=searchable && !matchMedia('(pointer:coarse)').matches?field:list;
    panel.hidden=false;
    button.setAttribute('aria-expanded','true');
    populate();
    focusTarget.focus({preventScroll:true});
  }
  function choose(row){
    if(!row || !current) return;
    const {select}=current;
    select.selectedIndex=Number(row.dataset.index);
    close();
    select.dispatchEvent(new Event('change',{bubbles:true}));
  }
  for(const select of document.querySelectorAll('#library select')){
    const button=document.createElement('button');
    button.type='button';
    button.className='picker-button';
    button.dataset.for=select.id;
    button.setAttribute('aria-haspopup','listbox');
    button.setAttribute('aria-controls','choices');
    button.setAttribute('aria-expanded','false');
    button.innerHTML='<span></span>'+icon('down');
    const width=({venue:460,group:270,direction:214,subject:208,topic:196})[select.id]||156;
    const control={select,button,width};
    controls.push(control);
    button.onclick=()=>current===control?close():open(control);
    button.onkeydown=e=>{
      if(e.key==='ArrowDown'||e.key==='ArrowUp'){
        e.preventDefault();
        open(control);
      }
    };
    select.classList.add('enhanced');
    select.after(button);
  }
  field.onfocus=()=>{
    list.removeAttribute('aria-activedescendant');
    focusTarget=field;
    if(cursor) field.setAttribute('aria-activedescendant',cursor.id);
  };
  field.oninput=populate;
  list.onmousedown=e=>{if(e.target.closest('[role=option]')) e.preventDefault();};
  list.onclick=e=>choose(e.target.closest('[role=option]'));
  panel.onkeydown=e=>{
    if(e.isComposing) return;
    if(e.key==='Tab') return close();
    if(e.key==='Escape') {e.preventDefault();close();return;}
    if(e.key==='Enter'||(e.key===' ' && e.target===list)){
      e.preventDefault();choose(cursor);return;
    }
    const moves={ArrowDown:cursor?.nextElementSibling,ArrowUp:cursor?.previousElementSibling};
    if(e.target===list) Object.assign(moves,{Home:list.firstElementChild,End:list.lastElementChild});
    if(Object.hasOwn(moves,e.key)){
      e.preventDefault();
      if(moves[e.key]) highlight(moves[e.key]);
    }
  };
  function outside(e){
    if(current && !panel.contains(e.target) && !current.button.contains(e.target)) close(false);
  }
  document.addEventListener('pointerdown',outside);
  document.addEventListener('focusin',outside);
  window.addEventListener('scroll',position,{passive:true});
  window.addEventListener('resize',position);
  window.visualViewport?.addEventListener('resize',position);
  window.visualViewport?.addEventListener('scroll',position);
  return ()=>{close(false);sync();};
}

const syncPickers=setupPickers();

function setupSection(restore=false) {
  const grouped = active==='authors'||active==='conferences';
  $('kind').hidden=$('group').hidden=!grouped;
  $('kind').value=restore&&params.get('kind')==='related'?'related':'';
  options('group',active==='authors'?'全部作者':'全部刊会',grouped?data[active]:[],restore?params.get('group'):'');
  $('sort').value=active.startsWith('high_')?'citations':'date';
  $('saved').setAttribute('aria-pressed',active==='saved');
  $('title').textContent=active==='saved'?'我的收藏':active==='live'?'在线检索':sections[active][0];
  $('submit').hidden=active!=='live';
  $('filters').hidden=active==='live';
  $('q').placeholder=active==='live'?'输入关键词，按回车检索 OpenAlex':
    (innerWidth<620?'标题、作者、摘要或编号':'搜索标题、作者、摘要、DOI 或 arXiv 编号');
  for(const btn of $('nav').querySelectorAll('button')){
    if(btn.dataset.view===active) btn.setAttribute('aria-current','page');
    else btn.removeAttribute('aria-current');
  }
  if(!restore) {
    for(const id of ['q','direction','topic','subject','venue','year']) $(id).value='';
    $('target').checked=false;
    page=1;
  }
}

function navigate(view) {
  if(active==='live') remote=[];
  active=view;
  setupSection();
  render();
  window.scrollTo({top:0});
}

function remember() {
  if(location.protocol==='file:') return;
  const state=new URLSearchParams();
  if(active!=='all' && active!=='live') state.set('view',active);
  if(active!=='live') {
    for(const key of ['q','direction','topic','subject','venue','year','group','kind','sort']){
      if($(key).value) state.set(key,$(key).value);
    }
    if($('target').checked) state.set('target','1');
    if(page>1) state.set('page',page);
  }
  history.replaceState(null,'',location.pathname+(state.size?'?'+state:''));
}

function render() {
  const words=$('q').value.trim().toLowerCase().split(/\s+/);
  const byCites=$('sort').value==='citations';
  const match=(id,value)=>!$(id).value||$(id).value===String(value);
  const list = active==='saved'?[...saved.values()].map(indexPaper):papers;
  results=active==='live'?[...remote]:list.filter(({p,text})=>
    (active==='saved'||inSection(p,active)) && words.every(w=>text.includes(w)) &&
    match('topic',p.topic) && match('venue',p.venueLabel) && match('year',p.year) && (!$('target').checked||p.target) &&
    (!$('subject').value||p.subjects.includes($('subject').value)) &&
    (!$('direction').value||p.directions?.includes($('direction').value)));
  results.sort(({p:a},{p:b})=>{
    const c=b.citations-a.citations;
    const d=String(b.date||b.year||'').localeCompare(String(a.date||a.year||''));
    return byCites?c||d:d||c;
  });
  const maxPage=Math.ceil(results.length/size)||1;
  page=Math.min(page,maxPage);
  const start=(page-1)*size;
  $('total').textContent=results.length+' 篇';
  $('savedCount').textContent=saved.size;
  $('results').innerHTML=results.slice(start,start+size).map((item,i)=>card(item,start+i)).join('');
  if(!results.length){
    const message=active==='live'?'请输入关键词检索 OpenAlex。':active==='saved'&&!saved.size?
      '点击论文右侧的书签，即可在此设备上收藏。':'没有匹配的论文。';
    $('results').innerHTML=`<div class="empty">${message}<button id="back">${active==='all'?'清空筛选':'查看全部论文'}</button></div>`;
    $('back').onclick=()=>navigate('all');
  }
  syncPickers();
  const pager=$('pager');
  pager.replaceChildren();
  if(maxPage>1){
    const add=(n,label)=>{
      const b=document.createElement('button');
      b.textContent=label;
      b.disabled=n<1||n>maxPage;
      if(n===page) b.setAttribute('aria-current','page');
      b.onclick=()=>{page=n;render();$('title').parentElement.scrollIntoView();};
      pager.append(b);
    };
    add(page-1,'上一页');
    for(let n=1;n<=maxPage;n++){
      if(n===1||n===maxPage||Math.abs(n-page)<=1) add(n,n);
      else if(Math.abs(n-page)===2) pager.append('…');
    }
    add(page+1,'下一页');
  }
  remember();
}

function link(url,label,externalIcon=true) {
  if(!/^https?:\/\//i.test(url)) return '';
  return `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${label}${externalIcon?icon('arrow'):''}</a>`;
}

function card({p,id},index) {
  const isSaved=saved.has(id);
  const aid=encodeURIComponent(p.arxivId||'');
  const venue=p.venueLabel||'刊会待核';
  const count=p.citations||p.citationVerified ? '引用 '+p.citations.toLocaleString() : '引用待核';
  const source=p.citationSource;
  const details=Object.entries(p.citationSources||{}).map(([name,row])=>
    name+' · '+row.count+' 次'+(row.checked?' · 核验 '+row.checked:'')).join(' / ');
  return `<article data-index="${index}">
    <div class="meta">
      <span class="tag ${venue==='arXiv'?'preprint':''}" title="${esc(p.journal||p.venue)}">${esc(venue)}</span>
      ${p.subjects.length?`<span class="tag subject" title="${esc(p.subjects.join(', '))}">${esc(p.subjects[0])}</span>`:''}
      <time>${esc(p.date||p.year||'')}</time><span class="cites" title="${esc(details)}">${count}${source?' · '+esc(source):''}</span>
      <button class="save" aria-label="收藏论文" aria-pressed="${isSaved}">${icon('bookmark')}</button>
    </div>
    <h3>${link(p.url,esc(p.title),false)||esc(p.title)}</h3>
    <div class="byline">${esc(p.authors.join(', '))}</div>
    ${p.abstract?`<p class="abstract">${esc(p.abstract)}</p>`:''}
    ${details?`<details class="sources"><summary>引用来源与核验时间</summary>${esc(details)}</details>`:''}
    <div class="actions">
      ${p.abstract?`<button class="expand" aria-expanded="false">展开摘要 ${icon('down')}</button>`:''}
      ${link(p.url,p.doi?'DOI':p.url.includes('arxiv.org/')?'arXiv':p.url.includes('openalex.org/works?')?'按标题检索':'论文原文')}
      ${aid?link('https://arxiv.org/pdf/'+aid,'PDF'):''}
    </div></article>`;
}

$('results').onclick=event=>{
  const btn=event.target.closest('button');
  const article=btn?.closest('article');
  if(!article) return;
  if(btn.classList.contains('expand')){
    const expanded=article.querySelector('.abstract').classList.toggle('expanded');
    btn.setAttribute('aria-expanded',expanded);
    btn.innerHTML=(expanded?'收起摘要':'展开摘要')+icon('down');
    return;
  }
  const {id,p}=results[article.dataset.index];
  if(saved.has(id)) saved.delete(id); else saved.set(id,p);
  try { localStorage.setItem(storageKey,JSON.stringify([...saved])); }
  catch { note('浏览器无法保存收藏，当前改动只在此页面有效。'); }
  if(active==='saved') render();
  else {
    btn.setAttribute('aria-pressed',saved.has(id));
    $('savedCount').textContent=saved.size;
  }
};

async function getJSON(url,method='GET'){
  const response=await fetch(url,{method});
  if(!response.ok) throw new Error(response.status);
  return response.json();
}

async function start(){
  data=local?await getJSON('/api/catalog'):JSON.parse($('collection').textContent);
  papers=data.papers.map(indexPaper);
  for(const {p,id} of papers) if(saved.has(id)) saved.set(id,p);
  const stamp=new Date(data.updated).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',month:'2-digit',
    day:'2-digit',year:'numeric',hour:'2-digit',minute:'2-digit',hour12:false});
  $('summary').innerHTML=`<span><strong>${data.counts.all}</strong> 篇论文</span><span>${data.authors.length} 位关注作者</span><span>${data.conferences.length} 个刊会分组</span><span>更新于 ${stamp} 北京时间</span>`;
  if(data.fallback?.length){
    const labels={'OpenAlex ptc':'OpenAlex 预设时间控制','OpenAlex high':'OpenAlex 高引',Crossref:'近期刊会论文','IEEE PTC':'PTC 专题','IEEE high':'IEEE 高引',high_citation:'百引论文',authors:'作者索引',conferences:'刊会索引',preprints:'预印本'};
    note('本次检索未取全，'+data.fallback.map(x=>labels[x]||x).join('、')+'包含上次采集的记录。');
  }
  $('nav').innerHTML=Object.entries(sections).map(([id,[label,key]])=>{
    const n=data[id]?.length??data.counts[id]??0;
    return (id==='all'?'<h3>论文集合</h3>':id==='authors'?'<h3>探索</h3>':'')+
      `<button data-view="${id}">${icon(key)}${label}<small>${n}</small></button>`;
  }).join('');
  const distinct=values=>[...new Set(values.filter(Boolean))].sort();
  options('venue','全部刊会',distinct(data.papers.map(p=>p.venueLabel)));
  options('year','全部年份',distinct(data.papers.map(p=>p.year)).reverse());
  options('direction','研究方向',data.keywords.map(k=>[k.code,k.zh]));
  options('subject','全部学科',distinct(data.papers.flatMap(p=>p.subjects)));
  setupSection(true);
  for(const id of ['q','topic','subject','venue','year','direction','sort']){
    if(params.has(id)) $(id).value=params.get(id);
  }
  $('target').checked=params.get('target')==='1';
  $('nav').onclick=e=>{const btn=e.target.closest('button');if(btn) navigate(btn.dataset.view);};
  $('saved').onclick=()=>navigate(active==='saved'?'all':'saved');
  $('reset').onclick=()=>navigate(active);
  $('density').onclick=()=>{
    const compact=$('results').classList.toggle('compact');
    $('density').setAttribute('aria-pressed',compact);
    $('density').innerHTML=icon('list')+(compact?'摘要视图':'紧凑视图');
  };
  for(const id of ['sort','filters']) $(id).onchange=()=>{page=1;render();};
  $('q').oninput=()=>{if(active!=='live'){page=1;render();}};
  document.addEventListener('keydown',e=>{
    if(e.key==='/'&&!e.ctrlKey&&!e.metaKey&&!e.altKey&&!e.target.matches('input,select,textarea')){
      e.preventDefault();$('q').focus();
    }
  });
  $('live').hidden=$('refresh').hidden=!local;
  $('live').onclick=()=>navigate(active==='live'?'all':'live');
  $('refresh').onclick=async()=>{
    $('refresh').disabled=true;
    try { await getJSON('/api/refresh','POST');location.reload(); }
    catch { note('同步失败，已保留上次数据。'); }
    finally { $('refresh').disabled=false; }
  };
  $('search').onsubmit=async e=>{
    e.preventDefault();
    if(active!=='live'||$('submit').disabled) return;
    $('submit').disabled=true;
    $('submit').textContent='检索中…';
    const q=$('q').value.trim();
    try {
      const response=await getJSON('/api/search/realtime?keyword='+encodeURIComponent(q));
      if(active!=='live'||q!==$('q').value.trim()) return;
      remote=response.papers.map(indexPaper);
      page=1;render();note(remote.length?'':'没有找到匹配的论文。');
    } catch { note('OpenAlex 暂不可用，请稍后重试。'); }
    finally { $('submit').disabled=false;$('submit').textContent='检索'; }
  };
  render();
}

start().catch(error=>{
  console.error(error);
  note('文献库暂时无法读取，请刷新页面重试。');
});
