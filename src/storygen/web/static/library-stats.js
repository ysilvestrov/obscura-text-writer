// LIBRARY-STATS: the «Статистика» section of the library block: daily counters of the story or the whole library, and
// the labelled link for a post. Nothing is asked until the section is opened; titles and sources are shown as text only.
export const NETWORKS=['facebook','instagram','threads','telegram','x','reddit'];
const EVENTS=['book','chapter','epub','pdf'];
const EVENT_KEYS={book:'library_stats.event.book',chapter:'library_stats.event.chapter',epub:'library_stats.event.epub',pdf:'library_stats.event.pdf'};
const SOURCE_KEYS={site:'library_stats.source.site',direct:'library_stats.source.direct',other:'library_stats.source.other'};
const SCOPE_KEYS={story:'library_stats.scope.story',library:'library_stats.scope.library'};
const PERIOD_KEYS={7:'library_stats.period.week',30:'library_stats.period.month',90:'library_stats.period.quarter',all:'library_stats.period.all'};
const SOURCE_LIMIT=32,CAMPAIGN_LIMIT=64,DAY_MS=86400000;

const total=counts=>EVENTS.reduce((sum,event)=>sum+counts[event],0);

// The label the library will keep: '' for a blank text, null for one the library would not accept (STATS-001).
export function labelValue(text,limit){
  const value=text.trim().toLowerCase().replace(/\s+/g,'-');
  return value===''||(value.length<=limit&&/^[a-z0-9][a-z0-9._-]*$/.test(value))?value:null;
}
export function postLink(address,source,campaign){
  const url=new URL(address);
  url.searchParams.set('utm_source',source);
  if(campaign)url.searchParams.set('utm_campaign',campaign);
  return url.href;
}
// The library names only the days that had openings: the others are zeros, and days before the counting are not shown.
export function chartDays(data){
  const known=new Map(data.days.map(day=>[day.day,day])),days=[],first=data.since>data.from?data.since:data.from;
  for(let time=Date.parse(first);time<=Date.parse(data.to);time+=DAY_MS){
    const day=new Date(time).toISOString().slice(0,10);
    days.push(known.get(day)??{day,book:0,chapter:0,epub:0,pdf:0});
  }
  return days;
}

export function mountLibraryStats(host,{storyId,request,i18n}){
  const {t,uiText,uiAttr,diagnostic,formatDay,formatNumber}=i18n;
  const make=(tag,className='',props={})=>Object.assign(document.createElement(tag),className?{className}:{},props);
  const say=(element,render)=>{uiText(element,'textContent',render);return element};
  const field=(key,control)=>{const label=make('label');label.append(say(make('span'),()=>t(key)),control);return label};
  const choice=(className,keys,chosen)=>{
    const select=make('select',className);
    select.append(...Object.keys(keys).map(value=>say(make('option','',{value}),()=>t(keys[value]))));
    select.value=chosen;return select;
  };

  const box=make('details','library-stats'),summary=say(make('summary'),()=>t('library_stats.title'));
  const scope=choice('library-stats-scope',SCOPE_KEYS,'story'),period=choice('library-stats-period',PERIOD_KEYS,'30');
  const refresh=say(make('button','secondary library-stats-refresh',{type:'button'}),()=>t('library_stats.refresh'));
  const controls=make('div','actions library-stats-controls');
  controls.append(field('library_stats.scope',scope),field('library_stats.period',period),refresh);
  const status=make('p','library-stats-status');status.setAttribute('role','status');
  const body=make('div','library-stats-body');

  // ---- numbers ----
  const table=(className,captionKey,heads,rows)=>{
    const wrap=make('div','library-stats-wrap'),element=make('table',className+' library-stats-table'),head=make('thead'),headRow=make('tr'),content=make('tbody');
    headRow.append(...heads.map(([key,numeric])=>{const cell=say(make('th',numeric?'is-number':''),()=>t(key));cell.setAttribute('scope','col');return cell}));
    head.append(headRow);
    content.append(...rows.map(cells=>{const row=make('tr');row.append(...cells);return row}));
    element.append(say(make('caption'),()=>t(captionKey)),head,content);wrap.append(element);
    // A wide table scrolls inside its own box: the keyboard must reach it.
    wrap.tabIndex=0;wrap.setAttribute('role','region');uiAttr(wrap,'aria-label',()=>t(captionKey));
    return wrap;
  };
  const eventHeads=EVENTS.map(event=>[EVENT_KEYS[event],true]);
  const text=render=>say(make('td'),render),number=value=>say(make('td','is-number'),()=>formatNumber(value));
  const counts=item=>EVENTS.map(event=>number(item[event]));

  function chart(days){
    const figure=make('div','library-stats-figure'),wrap=make('div','library-stats-plot'),track=make('div','library-stats-track'),plot=make('div','library-stats-chart'),axis=make('div','library-stats-axis');
    const top=Math.max(1,...days.map(total));
    plot.setAttribute('aria-hidden','true');axis.setAttribute('aria-hidden','true');
    plot.append(...days.map(day=>{
      const column=make('div','library-stats-day'),bar=make('span');
      bar.style.height=total(day)/top*100+'%';
      uiAttr(column,'title',()=>[formatDay(day.day),...EVENTS.map(event=>t(EVENT_KEYS[event])+': '+formatNumber(day[event]))].join('\n'));
      column.append(bar);return column;
    }));
    axis.append(say(make('span'),()=>formatDay(days[0].day)),say(make('span'),()=>formatDay(days.at(-1).day)));
    // One track for the bars and their dates: a chart wider than the page scrolls both together.
    track.append(plot,axis);wrap.append(track);
    const more=make('details','library-stats-more');
    more.append(say(make('summary'),()=>t('library_stats.days_table')),table('library-stats-days','library_stats.days',[['library_stats.day',false],...eventHeads],
      days.map(day=>[text(()=>formatDay(day.day)),...counts(day)])));
    figure.append(say(make('p','library-stats-caption'),()=>t('library_stats.chart',{p0:formatNumber(top)})),wrap,more);
    return figure;
  }
  const items=data=>data.books
    ?table('library-stats-items','library_stats.books',[['library_stats.book',false],...eventHeads],data.books.map(book=>[
      text(()=>book.title??book.local_title??t('library_stats.removed_book',{p0:book.edition_id.slice(0,8)})),...counts(book)]))
    :table('library-stats-items','library_stats.chapters',[['library_stats.number',true],['library_stats.name',false],['library_stats.openings',true]],
      data.chapters.map(chapter=>[number(chapter.n),text(()=>chapter.title??t('library_stats.removed_chapter',{p0:chapter.n})),number(chapter.count)]));
  const sourceName=item=>SOURCE_KEYS[item.via]?t(SOURCE_KEYS[item.via]):item.campaign?item.source+' / '+item.campaign:item.source;

  function show(data){
    const shown=data.books?'library':'story',first=data.since>data.from?data.since:data.from,parts=[];
    parts.push(say(make('p','library-stats-shown'),()=>t('library_stats.shown',{p0:t(SCOPE_KEYS[shown]),p1:formatDay(first),p2:formatDay(data.to)})));
    const totals=make('dl','library-stats-totals');
    totals.append(...EVENTS.map(event=>{
      const tile=make('div');tile.append(say(make('dt'),()=>t(EVENT_KEYS[event])),say(make('dd'),()=>formatNumber(data.totals[event])));return tile;
    }));
    parts.push(totals);
    if(total(data.totals)===0)parts.push(say(make('p','library-stats-empty'),()=>t('library_stats.empty')));
    else{
      const days=chartDays(data);
      if(days.length)parts.push(chart(days));
      parts.push(items(data),table('library-stats-sources','library_stats.sources',[['library_stats.source',false],...eventHeads],
        data.sources.map(item=>[text(()=>sourceName(item)),...counts(item)])));
      if(data.sources_omitted>0)parts.push(say(make('p','muted library-stats-omitted'),()=>t('library_stats.omitted',{p0:formatNumber(data.sources_omitted)})));
    }
    parts.push(say(make('p','muted library-stats-note'),()=>t('library_stats.note',{p0:formatDay(data.since)})));
    body.replaceChildren(...parts);
    // A long chart opens at its newest day.
    const plot=body.querySelector('.library-stats-plot');if(plot)plot.scrollLeft=plot.scrollWidth;
  }

  // Only the newest request may change the section: an older answer or failure that comes late is dropped.
  let asked=0,loaded=false;
  async function load(){
    const mine=++asked,base=scope.value==='library'?'/api/library/stats':`/api/stories/${encodeURIComponent(storyId)}/library/stats`;
    say(status,()=>t('library_stats.loading'));
    try{
      const data=await request(base+'?days='+period.value);
      if(mine!==asked)return;
      loaded=true;show(data);say(status,()=>'');
    }catch(error){
      if(mine!==asked)return;
      const reason=error?.data?.issues?.[0]??error?.data?.error??error?.message;
      say(status,()=>diagnostic(reason));
    }
  }
  box.addEventListener('toggle',()=>{if(box.open&&!loaded)void load()});
  scope.addEventListener('change',()=>void load());
  period.addEventListener('change',()=>void load());
  refresh.onclick=()=>void load();

  // ---- the link for a post ----
  const post=make('section','library-post',{hidden:true});
  const networks=make('datalist','library-post-networks',{id:'library-post-networks'});
  networks.append(...NETWORKS.map(value=>make('option','',{value})));
  const labelled=(name,key,limit)=>{
    const input=make('input','library-post-'+name,{type:'text',spellcheck:false,autocomplete:'off'});
    const hint=say(make('small','library-post-'+name+'-hint',{id:'library-post-'+name+'-hint',hidden:true}),()=>t('library_stats.post.invalid'));
    input.setAttribute('aria-describedby',hint.id);
    const label=field(key,input);label.append(hint);
    return {input,hint,label,value:()=>labelValue(input.value,limit)};
  };
  const source=labelled('source','library_stats.post.source',SOURCE_LIMIT),campaign=labelled('campaign','library_stats.post.campaign',CAMPAIGN_LIMIT);
  source.input.setAttribute('list',networks.id);
  const fields=make('div','library-post-fields');fields.append(source.label,campaign.label,networks);
  const link=make('p','library-post-link'),copy=say(make('button','secondary library-post-copy',{type:'button',disabled:true}),()=>t('library_stats.post.copy'));
  const postStatus=make('p','library-post-status');postStatus.setAttribute('role','status');
  const postActions=make('div','actions');postActions.append(copy);
  post.append(say(make('h3'),()=>t('library_stats.post.title')),say(make('p','muted'),()=>t('library_stats.post.intro')),fields,link,postActions,postStatus);
  let address=null,made='';
  function draw(){
    const from=source.value(),about=campaign.value();
    for(const [entry,value] of [[source,from],[campaign,about]]){entry.hint.hidden=value!==null;entry.input.setAttribute('aria-invalid',String(value===null))}
    made=address&&from&&about!==null?postLink(address,from,about):'';
    say(link,()=>made);copy.disabled=!made;
  }
  for(const entry of [source,campaign])entry.input.addEventListener('input',()=>{say(postStatus,()=>'');draw()});
  copy.onclick=async()=>{
    try{await navigator.clipboard.writeText(made);say(postStatus,()=>t('library_stats.post.copied'))}
    catch{say(postStatus,()=>t('library_stats.post.copy_failed'))}
  };

  box.append(summary,controls,status,body,post);host.append(box);
  return {setPublished(published){
    const next=published?.url??null;
    if(next!==address)say(postStatus,()=>'');
    address=next;post.hidden=!address;draw();
  }};
}
