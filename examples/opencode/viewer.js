'use strict'
const byId=id=>document.getElementById(id)
const plan=JSON.parse(byId('plan').textContent), log=JSON.parse(byId('log').textContent)
const files=plan.decisions, selected=files.filter(d=>d.run)
const escapeText=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const num=n=>n.toLocaleString('en-US')
const score=v=>(v*100).toFixed(3)+'%'
const svg=id=>'<svg aria-hidden="true"><use href="#'+id+'"/></svg>'
const leaf=f=>f.slice(f.lastIndexOf('/')+1)
const reason=d=>({edited:'Edited',flagged:'Flagged',mandatory:'Mandatory','predicted-skip':'Below cutoff'}[d.reason]||d.reason)
const distance=n=>n<0?'No path':n===0?'Edited':n+' hop'+(n===1?'':'s')
const search=byId('search-box'), project=byId('package'), sortSelect=byId('sort-select'), rows=byId('rows')
const drawer=byId('drawer'),plot=byId('plot'),tip=byId('tip')
const byFile=new Map(files.map((d,i)=>[d.file,i]))
const tabs=[...document.querySelectorAll('[data-scope]')], sorters=[...document.querySelectorAll('[data-sort]')]
let mode='selected',order='file',direction=1,page=0,filtered=[]
const limit=40
document.documentElement.style.setProperty('--threshold',(plan.threshold/0.02*100)+'%')
for(const pkg of [...new Set(files.map(d=>d.project))].sort()){
 const option=new Option(pkg.replace(/^packages\//,''),pkg); option.title=pkg; project.add(option)
}
function active(index,on){
 for(const elem of document.querySelectorAll('[data-row="'+index+'"]')) elem.classList.toggle('active',on)
}
function graph(){
 const w=plot.clientWidth,h=plot.clientHeight
 if(!w)return
 const compact=w<460,left=compact?54:61,right=w-15,top=31,bottom=h-24,step=(bottom-top)/5
 const x=v=>left+(right-left)*v/.02
 const y=n=>top+step*({0:0,1:1,2:1,3:2,4:3,5:4,6:4,'-1':5}[n])
 const labels=['Edited','2 hops','3 hops','4 hops','5–6 hops','No path']
 let parts=['<svg viewBox="0 0 '+w+' '+h+'" aria-hidden="true">']
 labels.forEach((str,i)=>{
  const row=top+i*step
  parts.push('<text x="0" y="'+(row+3.5)+'">'+str+'</text><line x1="'+left+'" x2="'+right+'" y1="'+row+'" y2="'+row+'" stroke="#37353b"/>')
 })
 for(let j=0;j<=4;j++){
  const loc=x(j*.005)
  parts.push('<line x1="'+loc+'" x2="'+loc+'" y1="23" y2="'+(bottom+7)+'" stroke="#454248" stroke-dasharray="1 4"/><text text-anchor="middle" x="'+loc+'" y="'+(h-1)+'">'+(j*.5)+'%</text>')
 }
 const cut=x(plan.threshold)
 parts.push('<line x1="'+cut+'" x2="'+cut+'" y1="19" y2="'+(bottom+7)+'" stroke="#fa6074" stroke-dasharray="3 4"/><text class="cutoff" text-anchor="middle" x="'+cut+'" y="11">'+score(plan.threshold)+' cutoff</text>')
 files.forEach((d,i)=>{
  if(d.run)return
  const jitter=((i*47%83)/83-.5)*step*.54
  parts.push('<circle cx="'+x(d.score).toFixed(2)+'" cy="'+(y(d.distance)+jitter).toFixed(2)+'" r="'+(compact?1.25:1.55)+'" fill="#b2aeb8" opacity=".59"/>')
 })
 parts.push('</svg>')
 plot.innerHTML=parts.join('')
 selected.forEach(d=>{
  const button=document.createElement('button'),index=byFile.get(d.file)
  button.className='point';button.dataset.row=index
  button.style.left=x(d.score)+'px';button.style.top=y(d.distance)+'px'
  button.setAttribute('aria-label',leaf(d.file)+', '+score(d.score)+', '+distance(d.distance))
  const enter=()=>{tip.textContent=leaf(d.file)+' · '+score(d.score);tip.hidden=false;active(index,true)}
  const leave=()=>{tip.hidden=true;active(index,false)}
  button.onmouseenter=button.onfocus=enter
  button.onmouseleave=button.onblur=leave
  button.onclick=()=>{leave();fileDetails(d)}
  plot.append(button)
 })
}
function setScope(scope){
 mode=scope;page=0
 for(const t of tabs)t.setAttribute('aria-pressed',String(t.dataset.scope===mode))
 render()
}
function sortBy(key,dir){
 order=key;direction=dir;page=0
 sortSelect.value=order+':'+direction
 render()
}
function render(){
 const needle=search.value.trim().toLowerCase()
 filtered=files.filter(d=>(mode==='all'||d.run===(mode==='selected'))&&
  (!project.value||project.value===d.project)&&(!needle||d.file.toLowerCase().includes(needle)))
 const val=d=>order==='distance'?(d.distance<0?Infinity:d.distance):order==='reason'?reason(d):d[order]
 filtered.sort((a,b)=>{
  const l=val(a),r=val(b)
  return l===r?a.file.localeCompare(b.file,'en'):direction*(l<r?-1:1)
 })
 for(const b of sorters){
  if(!b.dataset.label)b.dataset.label=b.textContent
  b.innerHTML=b.dataset.label+svg(order===b.dataset.sort?'sort':'switch')
  if(order===b.dataset.sort)b.parentNode.setAttribute('aria-sort',direction===1?'ascending':'descending')
  else b.parentNode.removeAttribute('aria-sort')
 }
 const start=page*limit, end=Math.min(start+limit,filtered.length)
 rows.innerHTML=filtered.slice(start,end).map(d=>{
  const filename=leaf(d.file),path=d.file.slice(0,d.file.length-filename.length)
  return '<tr class="'+(d.run?'run':'unrun')+'" data-row="'+byFile.get(d.file)+'">'+
    '<td><button class="open-file" aria-label="Inspect '+escapeText(d.file)+'"><span><b>'+escapeText(path)+'</b>'+escapeText(filename)+'</span></button></td>'+
    '<td><span class="reason">'+svg(d.reason==='edited'?'edit':d.run?'flag':'minus')+escapeText(reason(d))+'</span></td>'+
    '<td><span class="hop">'+(d.distance===0?'0 hops':distance(d.distance))+'</span></td>'+
    '<td><span class="score"><i class="track" aria-hidden="true"><b style="width:'+(d.score/.02*100)+'%"></b></i>'+score(d.score)+'</span></td>'+
    '<td>'+svg('chev')+'</td></tr>'
 }).join('')
 for(const row of rows.children){
  const i=row.dataset.row
  row.onmouseenter=row.onfocusin=()=>active(i,true)
  row.onmouseleave=row.onfocusout=()=>active(i,false)
  row.onclick=()=>fileDetails(files[i])
 }
 byId('empty').hidden=!!filtered.length
 byId('range').textContent=filtered.length?num(start+1)+'–'+num(end)+' of '+num(filtered.length)+' files':'0 files'
 byId('pager').hidden=filtered.length<=limit
 byId('page').textContent='Page '+(page+1)+' of '+Math.ceil(filtered.length/limit)
 byId('prev').disabled=page===0;byId('next').disabled=end>=filtered.length
}
function panel(label,title,html){
 byId('context').innerHTML='<div class="eyelabel">'+label+'</div><h2 id="drawer-title">'+escapeText(title)+'</h2>'+html
 drawer.showModal();drawer.scrollTop=0
}
function facts(list){
 return '<dl>'+list.map(([key,value])=>'<div><dt>'+key+'</dt><dd>'+escapeText(value)+'</dd></div>').join('')+'</dl>'
}
function method(){
 return '<h3>How selection works</h3><p>Edited tests always run. For this change, the model also flagged four files at or above the '+score(plan.threshold)+' cutoff. Scores rank files and are not calibrated confidence estimates.</p>'+
 '<p>Distance counts the shortest chain of runtime imports from a test to an edited file. Zero means the test changed. “No path” means the scanner found no static connection.</p>'+
 '<p class="foot">The run covered only the selection. It established no safe head and did not audit the other 1,315 files.</p>'
}
function fileDetails(d){
 const explanation=d.reason==='edited'?'This test was edited in the pull request, so the selector included it automatically.':d.run?'Its model score cleared the cutoff, so Bun included it in the selected batch.':'Its model score was below the cutoff. This file has no test result from the run.'
 panel(d.run?'SELECTED FILE':'UNSELECTED FILE',leaf(d.file),
   '<p><code>'+escapeText(d.file)+'</code></p>'+facts([
   ['Execution',d.run?'Ran in the selected batch':'Not run'],['Reason',reason(d)],['Project',d.project],
   ['Import distance',d.distance===0?'0 hops · edited':distance(d.distance)],['Model score',score(d.score)],['Cutoff',score(plan.threshold)]])+
   '<p>'+explanation+'</p>'+(d.run?'<p>Bun reported totals across the five files. Individual file counts are unavailable.</p>':'')+method())
}
function changes(){
 return '<h3>Changed files</h3><ul>'+plan.changed.map(f=>'<li>'+escapeText(f)+'</li>').join('')+'</ul>'+
   '<h3>Merge commit</h3><p><code>'+escapeText(plan.commit)+'</code></p><h3>Base commit</h3><p><code>'+escapeText(plan.base)+'</code></p>'
}
byId('details').onclick=()=>panel('RUN DETAILS','OpenCode #77775',
  '<h3>Bun output</h3><pre>'+escapeText(log.text)+'</pre>'+facts([
  ['Selected',plan.selected+' of '+num(plan.total)+' files'],['Selected batch exit code',plan.exitCode],
  ['Planning',(plan.planningMs/1000).toFixed(3)+' s'],['Batch execution',(plan.result.elapsedMs/1000).toFixed(3)+' s'],
  ['Syntax cache hits',num(plan.syntaxHits)],['Syntax cache misses',num(plan.syntaxMisses)]])+
  '<p>Bun reports its own duration in the log. Batch execution includes the time the Blood runner spent starting and waiting for Bun.</p>'+changes()+
  '<h3>Decision chain</h3><p><code>'+escapeText(plan.factory.heads.chain)+'</code></p>'+
  '<h3>Classifier digest</h3><p><code>'+escapeText(plan.classifier)+'</code></p>'+method())
byId('changes').onclick=()=>panel('PULL REQUEST','OpenCode #77775',changes())
byId('method').onclick=()=>panel('SELECTION POLICY','Five files selected',method())
byId('dismiss').onclick=()=>drawer.close()
drawer.addEventListener('click',e=>{if(e.target===drawer&&e.clientX<drawer.getBoundingClientRect().left)drawer.close()})
byId('save').onclick=()=>{
 const href=URL.createObjectURL(new Blob([JSON.stringify(plan,null,2)+'\n'],{type:'application/json'}))
 const link=document.createElement('a');link.href=href;link.download='opencode-77775-run.json';link.click()
 setTimeout(()=>URL.revokeObjectURL(href),1000)
}
tabs.forEach(t=>t.onclick=()=>setScope(t.dataset.scope))
sorters.forEach(b=>b.onclick=()=>sortBy(b.dataset.sort,b.dataset.sort===order?-direction:b.dataset.sort==='score'?-1:1))
sortSelect.onchange=()=>{const [key,dir]=sortSelect.value.split(':');sortBy(key,Number(dir))}
search.oninput=()=>setScope('all')
project.onchange=()=>setScope('all')
byId('reset').onclick=()=>{search.value='';project.value='';setScope('selected');search.focus()}
function turn(delta){
 page+=delta; render()
 document.querySelector('.tools').scrollIntoView({block:'start'})
 rows.querySelector('button')?.focus({preventScroll:true})
}
byId('prev').onclick=()=>turn(-1)
byId('next').onclick=()=>turn(1)
document.addEventListener('keydown',e=>{
 if(drawer.open||e.ctrlKey||e.metaKey||e.altKey)return
 if(e.key==='/'&&document.activeElement!==search){e.preventDefault();search.focus();search.select()}
})
new ResizeObserver(graph).observe(plot)
render();graph()
