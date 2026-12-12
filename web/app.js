const $ = selector => document.querySelector(selector)
const modal = $('#modal'), home = $('#home'), result = $('#result'), form = $('#request')
const icon = name => '<svg class="icon" aria-hidden="true"><use href="/icons.svg#' + name + '"/></svg>'
document.querySelectorAll('[data-icon]').forEach(i=>i.outerHTML=icon(i.dataset.icon))
const esc = value => String(value).replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';')
const get = (key,fallback) => {try {return JSON.parse(localStorage.getItem(key)) ?? fallback} catch {return fallback}}
const save = (key,value) => {try {localStorage.setItem(key,JSON.stringify(value))} catch {notify('Browser storage is full. Download the brief to save it.')}}
let mode = get('mode','snapshot'), config, timer, busy = false
form.currency.value = get('currency','USD')

async function api(url,data){
  const res=await fetch('/api/'+url,data?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)}:{})
  if(!res.ok){
    const detail=(await res.json().catch(()=>({}))).detail
    throw Error(typeof detail==='string'?detail:'Could not complete this step. Check your inputs and try again.')
  }
  return res.json()
}
function notify(text){
  const toast=$('#toast')
  toast.textContent=text
  toast.hidden=false
  clearTimeout(timer)
  timer=setTimeout(()=>toast.hidden=true,4500)
}
function show(title,html){
  modal.innerHTML='<div class="form-heading"><h2>'+title+'</h2><button class="quiet" aria-label="Close" id="close">'+icon('X')+'</button></div>'+html
  if(!modal.open)modal.showModal()
  $('#close').onclick=()=>modal.close()
}
modal.oncancel=e=>{if(busy)e.preventDefault()}
function sourceLabel(){
  $('#source span').textContent=mode==='snapshot'?'Snapshot':'Live data'
  $('#foot').innerHTML=(mode==='snapshot'?'Using '+config.count.toLocaleString('en-US')+' saved job postings from '+new Date(config.date+'T12:00:00').toLocaleDateString('en-US',{month:'short',day:'numeric',year:'numeric'}):esc(config.live)+' · '+(config.model?'AI-assisted analysis':'Keyword analysis'))+' &nbsp;·&nbsp; <button>Data settings</button>'
  $('#foot button').onclick=settings
}
api('config').then(c=>{config=c;sourceLabel()}).catch(()=>notify('Could not reach the Scout server.'))
function settings(){
  if(!config)return
  const option=(id,name,info,symbol)=>'<button class="choice '+(mode===id?'active':'')+'" data-mode="'+id+'">'+icon(symbol)+'<span>'+name+'<small>'+info+'</small></span>'+(mode===id?icon('Check'):'')+'</button>'
  show('Data settings',option('snapshot','Snapshot','Search '+config.count+' saved listings from seven tech employers as of '+config.date+'. Uses keywords and works offline. Best coverage in San Francisco and New York.','Database')+
    option('live','Live search · '+config.live,(config.live==='Adzuna'?'Search the configured Adzuna market. ':'Fetch openings from the same seven employers. ')+(config.model?'Requests and job excerpts go to the configured AI model. API fees may apply.':'No model key configured. Uses keyword analysis.'),'Globe2')+
    '<p>Currency filters comparable salaries. Scout does not convert exchange rates.</p>')
  modal.querySelectorAll('[data-mode]').forEach(b=>b.onclick=()=>{mode=b.dataset.mode;save('mode',mode);sourceLabel();modal.close()})
}
$('#source').onclick=settings
$('#history').onclick=()=>{
  const records=get('history',[])
  show('Brief history',records.length?'<p>Up to ten briefs saved in this browser.</p>'+records.map(({brief:b},i)=>'<button class="example" data-id="'+i+'"><span>'+esc(b.role)+'<small>'+esc(b.location)+' · '+b.run_notes.as_of+' · '+b.run_notes.analysed+' postings</small></span>'+icon('ArrowRight')+'</button>').join('')+'<div class="actions"><button id="clear">'+icon('Trash2')+'Clear history</button></div>':'<p>Generate a brief to see it here. Briefs are stored in this browser.</p>')
  modal.querySelectorAll('[data-id]').forEach(btn=>btn.onclick=()=>render(records[btn.dataset.id]))
  if($('#clear'))$('#clear').onclick=()=>{if(confirm('Delete saved briefs from this browser?')){save('history',[]);modal.close()}}
}
async function run(url,data){
  if(busy)return
  busy=true
  modal.innerHTML='<div class="form-heading"><h2>Preparing your brief</h2><span class="spin"></span></div><p>Checking the request and gathering matching postings…</p>'
  if(!modal.open)modal.showModal()
  try {
    const reply=await api(url,data)
    if(reply.pause)pause(reply)
    else{
      if(data)save('history',[reply,...get('history',[])].slice(0,10))
      render(reply)
    }
  }catch(e){modal.close();notify(e.message)}
  finally{busy=false}
}
form.onsubmit=e=>{
  e.preventDefault()
  const req=Object.fromEntries(new FormData(form))
  save('currency',req.currency)
  run('runs',{...req,mode,review:form.review.checked})
}
document.querySelectorAll('[data-case]').forEach(b=>b.onclick=()=>run('examples/'+b.dataset.case))
function pause({thread,token,pause}){
  const review=pause.kind==='review', p=pause.plan
  const field=(name,label,value='',attrs='maxlength="100"')=>'<label>'+esc(label)+'<input required name="'+name+'" value="'+esc(value)+'" '+attrs+'></label>'
  const controls=review?
    field('titles','Job titles, separated by commas',p.titles.join(', '),'maxlength="600"')+
    field('location','Location',p.location)+'<div class="two fields">'+
    field('days','Initial window (days)',p.days,'type="number" min="1" max="365"')+
    field('target','Target postings',p.target,'type="number" min="1" max="300"')+'</div>':
    Object.entries(pause.questions).map(([key,q])=>field(key,q)).join('')
  show(review?'Review search plan':'A little more detail', '<p>'+(review?'Start with the first title. Scout can add the remaining titles and widen the date range up to twice.':'Your search is paused. Answer below to continue the same request.')+'</p><form>'+controls+'<div class="actions"><button type="button" class="quiet">Cancel</button><button class="primary">'+(review?'Approve & search':'Continue')+icon('ArrowRight')+'</button></div></form>')
  const f=$('#modal form')
  f.querySelector('.quiet').onclick=()=>modal.close()
  f.querySelector('input').focus()
  f.onsubmit=e=>{
    e.preventDefault()
    const data=Object.fromEntries(new FormData(f))
    if(review){
      data.days=Number(data.days);data.target=Number(data.target)
      data.titles=data.titles.split(',').map(t=>t.trim()).filter(Boolean)
      if(!data.titles.length||data.titles.length>5||data.titles.some(t=>t.length>120))return alert('Use one to five titles, each up to 120 characters.')
    }
    run('runs/'+thread+'/'+token,data)
  }
}
function download(data,ext){
  const a=document.createElement('a')
  a.href=URL.createObjectURL(new Blob([data],{type:ext==='json'?'application/json':'text/markdown;charset=utf-8'}))
  a.download='market-brief.'+ext
  a.click()
  setTimeout(()=>URL.revokeObjectURL(a.href),1000)
}
function render({brief:b,markdown}){
  modal.close()
  home.hidden=true
  result.hidden=false
  const log=b.run_notes, rec=b.recommendations, pay=b.pay
  const bars=obj=>Object.entries(obj).map(([name,n])=>'<div class="bar"><b>'+esc(name)+'</b><div><span style="width:'+n*100/log.analysed+'%"></span></div>'+n+'</div>').join('')
  const metric=(label,value)=>'<div><small>'+label+'</small><strong>'+esc(value)+'</strong></div>'
  result.innerHTML='<div class="toolbar"><button id="back">'+icon('ArrowLeft')+'New brief</button><div><button id="md" class="outline">'+icon('Download')+'Markdown</button><button id="json" class="outline">'+icon('FileJson')+'JSON</button></div></div>'+
    '<h1>'+esc(b.role)+'</h1><p class="subtle">'+esc(b.location)+' · '+esc(log.source)+' · '+log.as_of+'</p>'+
    '<div class="card"><div class="metrics">'+metric('Matching postings',log.analysed)+metric('Median annual pay',pay.median?pay.currency+' '+pay.median.toLocaleString('en-US'):'Unavailable')+metric('Hiring outlook',b.outlook.rating)+'</div><p>'+esc(b.summary)+'</p><p class="subtle">'+esc(b.outlook.reason)+'</p>'+
    (log.analysed<log.plan.target?'<p class="tag Medium">Below target of '+log.plan.target+' postings</p>':'')+
    (log.analysed?'':'<p>Try a broader job title, a different location or another data source.</p>')+'</div>'+
    '<div class="card"><h2>Market insights</h2>'+b.insights.map((i,k)=>'<div class="insight"><h3>'+i.dimension+'</h3> <span class="tag '+i.confidence+'">'+i.confidence+' confidence · '+i.postings+' postings</span><p>'+esc(i.finding)+'</p>'+(k===2?bars(b.skills):k===0?bars(b.employers):'')+'</div>').join('')+'</div>'+
    '<div class="card"><h2>Recommendations</h2><p>Advertise as <b>'+esc(rec.title)+'</b></p><p>Salary band · '+esc(rec.salary_band||'Insufficient evidence')+'</p><p>Lead with '+(rec.skills.map(s=>'<span class="tag">'+esc(s)+'</span>').join('')||'skills confirmed by the hiring manager')+'</p></div>'+
    '<details class="card"><summary>Run notes</summary><p>Requested '+esc(log.original.role)+' in '+esc(log.original.location)+' · '+log.original.workplace+' · '+log.original.seniority+'</p>'+
    log.questions.map(q=>'<p>'+esc(q.question)+' <b>'+esc(q.answer)+'</b></p>').join('')+
    log.searches.map(s=>'<p>'+esc(s.titles.join(', '))+' · '+s.days+' days · '+s.total+' distinct matches so far</p>').join('')+
    '<ul>'+log.assumptions.map(a=>'<li>'+esc(a)+'</li>').join('')+'</ul></details>'+
    '<details class="card"><summary>Posting evidence ('+log.analysed+')</summary>'+
    b.evidence.map(r=>'<div class="insight"><a href="'+esc(r.url)+'" target="_blank" rel="noopener noreferrer">'+esc(r.title)+' ↗</a><small>'+esc(r.employer)+' · '+r.published+' · '+esc(r.salary||'No pay disclosed')+'</small><small>'+esc(r.skills.join(', '))+'</small></div>').join('')+'</details>'
  $('#md').onclick=()=>download(markdown,'md')
  $('#json').onclick=()=>download(JSON.stringify(b,null,2),'json')
  $('#back').onclick=()=>{result.hidden=true;home.hidden=false;landscape();window.scrollTo(0,0)}
  window.scrollTo(0,0)
}
