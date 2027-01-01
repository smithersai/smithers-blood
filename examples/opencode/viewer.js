'use strict'
const byId=id=>document.getElementById(id)
const plan=JSON.parse(byId('plan').textContent), log=JSON.parse(byId('log').textContent)
const files=plan.decisions, selected=files.filter(d=>d.run)
const escapeText=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const num=n=>n.toLocaleString('en-US')
const score=v=>(v*100).toFixed(3)+'%'
const svg=id=>'<svg aria-hidden="true"><use href="#'+id+'"/></svg>'
const leaf=f=>f.slice(f.lastIndexOf('/')+1)
const reasonLabel=key=>({edited:'Edited',flagged:'Flagged',mandatory:'Mandatory','predicted-skip':'Below cutoff'})[key]
const reason=d=>reasonLabel(d.reason)
const distance=n=>n<0?'No path':n===0?'Edited':n+' hop'+(n===1?'':'s')
const search=byId('search-box'), project=byId('package'), sortSelect=byId('sort-select'), rows=byId('rows')
const drawer=byId('drawer'),plot=byId('plot'),tip=byId('tip')
const byFile=new Map(files.map((d,i)=>[d.file,i]))
const tabs=[...document.querySelectorAll('[data-scope]')], sorters=[...document.querySelectorAll('[data-sort]')]
let mode='selected',order='file',direction=1,page=0,filtered=[]
const limit=40
for(const pkg of [...new Set(files.map(d=>d.project))].sort()){
 const option=new Option(pkg.replace(/^packages\//,''),pkg); option.title=pkg; project.add(option)
}
function active(index,on){
 for(const elem of document.querySelectorAll('[data-row="'+index+'"]')) elem.classList.toggle('active',on)
 const dot=marks.querySelector('[data-index="'+index+'"]')
 if(dot)dot.classList.toggle('active',on)
}
const slider=byId('cutoff'), simulate=byId('simulate'), marks=byId('marks')
const maximum=Number(slider.max)
const precise=value=>(value*100).toFixed(6).replace(/0+$/,'').replace(/\.$/,'')+'%'
let cutoff=plan.threshold, preview=null, recordedView=null
let bounds, dots=[], handles=[], drag=null
const projectedReason=d=>preview?reasonAt(d,cutoff):d.reason
const included=d=>projectedReason(d)!=='predicted-skip'
const changed=d=>included(d)!==d.run
const adjacent=()=>adjacentCutoffs(files,cutoff,maximum)
const pos=value=>bounds.left+(bounds.right-bounds.left)*value/maximum

function graph(){
 const w=plot.clientWidth,h=plot.clientHeight
 if(!w)return
 tip.hidden=true
 const compact=w<460,left=compact?54:61,right=w-15,top=27,bottom=h-37,step=(bottom-top)/5
 bounds={left,right,bottom}
 const y=n=>top+step*({0:0,1:1,2:1,3:2,4:3,5:4,6:4,'-1':5}[n])
 const labels=['Edited','2 hops','3 hops','4 hops','5–6 hops','No path']
 const parts=['<svg viewBox="0 0 '+w+' '+h+'" aria-hidden="true">']
 labels.forEach((str,i)=>{
  const row=top+i*step
  parts.push('<text x="0" y="'+(row+3.5)+'">'+str+'</text><line x1="'+left+'" x2="'+right+'" y1="'+row+'" y2="'+row+'" stroke="#37353b"/>')
 })
 for(let j=0;j<=4;j++){
  const loc=pos(j*maximum/4)
  parts.push('<line x1="'+loc+'" x2="'+loc+'" y1="19" y2="'+(bottom+8)+'" stroke="#49464c" stroke-dasharray="1 4"/><text text-anchor="middle" x="'+loc+'" y="'+(h-1)+'">'+(j*.5)+'%</text>')
 }
 const baseline=pos(plan.threshold)
 parts.push('<rect id="band" y="18" height="'+(bottom-2)+'" fill="#ffcf77" opacity=".07"/>')
 parts.push('<line x1="'+baseline+'" x2="'+baseline+'" y1="17" y2="'+(bottom+15)+'" stroke="#fa6074" stroke-dasharray="3 4"/>')
 files.forEach((d,i)=>{
  if(d.run)return
  const jitter=((i*47%83)/83-.5)*step*.54
  parts.push('<circle class="dot" data-index="'+i+'" cx="'+pos(d.score).toFixed(2)+'" cy="'+(y(d.distance)+jitter).toFixed(2)+'" r="'+(compact?1.25:1.55)+'"/>')
 })
 parts.push('<line id="trial-line" y1="17" y2="'+(bottom+15)+'"/><text id="trial-label" text-anchor="middle" y="11"></text></svg>')
 marks.innerHTML=parts.join('')
 slider.style.left=(left-8)+'px'
 slider.style.width=(right-left+16)+'px'
 dots=[...marks.querySelectorAll('.dot')].map(node=>({node,file:files[node.dataset.index],on:false}))
 handles=selected.map(d=>{
  const button=document.createElement('button'),index=byFile.get(d.file)
  button.className='point';button.dataset.row=index
  button.style.left=pos(d.score)+'px';button.style.top=y(d.distance)+'px'
  const enter=()=>{tip.textContent=leaf(d.file)+' · '+score(d.score);tip.hidden=false;active(index,true)}
  const leave=()=>{tip.hidden=true;active(index,false)}
  button.onmouseenter=button.onfocus=enter
  button.onmouseleave=button.onblur=leave
  button.onclick=()=>{leave();fileDetails(d)}
  marks.append(button)
  return {button,file:d}
 })
 paintGraph()
}
function paintGraph(){
 if(!bounds)return
 const x=pos(cutoff), recorded=pos(plan.threshold)
 const label=byId('trial-label')
 label.setAttribute('x',Math.min(bounds.right-41,Math.max(bounds.left+33,x)))
 label.textContent=score(cutoff)+(preview?' trial':' cutoff')
 byId('trial-line').setAttribute('x1',x)
 byId('trial-line').setAttribute('x2',x)
 byId('band').setAttribute('x',Math.min(x,recorded))
 byId('band').setAttribute('width',Math.abs(recorded-x))
 slider.value=String(cutoff)
 slider.setAttribute('aria-valuetext',precise(cutoff)+' · '+num(preview?.count??selected.length)+' files'+(preview?' in simulation':' recorded'))
 document.documentElement.style.setProperty('--threshold',(cutoff/maximum*100)+'%')
 for(const dot of dots){
  const on=!!preview && included(dot.file)
  if(dot.on!==on){
   dot.node.classList.toggle('added',on)
   dot.on=on
  }
 }
 for(const {button,file} of handles){
  button.classList.toggle('removed',!included(file))
  button.setAttribute('aria-label',leaf(file.file)+', '+score(file.score)+', '+distance(file.distance)+(!included(file)?', would be removed':''))
 }
}
function syncPreview(){
 document.body.classList.toggle('simulating',!!preview)
 byId('simulation').hidden=!preview
 document.querySelector('.compare-head').hidden=!preview
 const changes=preview?preview.added.length+preview.removed.length:0
 const count=preview?.count??selected.length
 const labels={
  changes:['Changes',changes], selected:[preview?'Would run':'Selected',count],
  all:['All files',files.length], omitted:[preview?'Would skip':'Not run',files.length-count]
 }
 for(const t of tabs){
  const [label,n]=labels[t.dataset.scope]
  t.hidden=t.dataset.scope==='changes'&&!preview
  t.innerHTML=label+' <span>'+num(n)+'</span>'
 }
 document.querySelector('.tabs').setAttribute('aria-label',preview?'Filter the simulation':'Filter by execution')
 simulate.setAttribute('aria-expanded',String(!!preview))
 simulate.title=preview?'Restore the recorded selection (Escape)':'Lower the cutoff to the next file score'
 simulate.innerHTML=svg(preview?'reset-arrow':'sliders')+'<span>'+(preview?'Reset cutoff':'Simulate cutoff')+'</span>'
 byId('delta-key').hidden=!changes
 if(preview){
  byId('delta-key').classList.toggle('outline',!preview.added.length)
  byId('delta-key').innerHTML='<i></i>'+(preview.added.length?'Added':'Removed')
  byId('would-count').textContent=num(count)+(count===1?' file':' files')+' would run'
  byId('difference').textContent=changes?num(changes)+(preview.added.length?' added':' removed'):'Same files'
  byId('comparison').textContent=score(plan.threshold)+' recorded → '+score(cutoff)+' trial'
  const {more,fewer}=adjacent()
  byId('more').disabled=more===null
  byId('fewer').disabled=fewer===null
 }
 paintGraph()
}
function trial(value){
 if(value===null||!Number.isFinite(value))return
 if(!preview){
  recordedView={mode,order,direction,page,query:search.value,project:project.value}
  mode='changes';order='score';direction=-1
  search.value='';project.value=''
 }
 cutoff=Math.min(maximum,Math.max(0,value))
 preview=compareSelection(files,cutoff)
 syncPreview()
 sortSelect.value=order+':'+direction
 setScope(mode)
}
function resetCutoff(){
 if(!preview)return
 const restoreFocus=byId('simulation').contains(document.activeElement)||document.activeElement.dataset?.scope==='changes'||rows.contains(document.activeElement)
 cutoff=plan.threshold
 preview=null
 ;({mode,order,direction,page}=recordedView)
 search.value=recordedView.query;project.value=recordedView.project
 sortSelect.value=order+':'+direction
 recordedView=null
 syncPreview()
 for(const t of tabs)t.setAttribute('aria-pressed',String(t.dataset.scope===mode))
 render()
 if(restoreFocus)simulate.focus()
}
simulate.onclick=()=>preview?resetCutoff():trial(adjacent().more??adjacent().fewer)
byId('more').onclick=()=>trial(adjacent().more)
byId('fewer').onclick=()=>trial(adjacent().fewer)
slider.oninput=()=>trial(slider.valueAsNumber)
slider.onkeydown=e=>{
 if(e.ctrlKey||e.altKey||e.metaKey)return
 const {more,fewer}=adjacent()
 const steps={ArrowLeft:more,ArrowDown:more,ArrowRight:fewer,ArrowUp:fewer,Home:0,End:maximum}
 if(Object.hasOwn(steps,e.key)){e.preventDefault();trial(steps[e.key])}
}
function scrub(event){
 const fraction=(event.clientX-plot.getBoundingClientRect().left-bounds.left)/(bounds.right-bounds.left)
 trial(Math.round(fraction*maximum*100000)/100000)
}
plot.onpointerdown=event=>{
 if(!bounds||!event.isPrimary||event.button!==0||event.target.closest('button,input'))return
 drag={id:event.pointerId, x:event.clientX, y:event.clientY, moving:event.pointerType!=='touch'}
 plot.setPointerCapture(event.pointerId)
 if(drag.moving)scrub(event)
}
// A vertical scroll that starts over the chart must leave the cutoff alone.
plot.onpointermove=event=>{
 if(event.pointerId!==drag?.id)return
 const dx=Math.abs(event.clientX-drag.x),dy=Math.abs(event.clientY-drag.y)
 if(!drag.moving&&dx>5&&dx>dy)drag.moving=true
 if(drag.moving)scrub(event)
}
plot.onpointerup=event=>{
 if(event.pointerId!==drag?.id)return
 if(drag.moving||Math.abs(event.clientY-drag.y)<5){
  scrub(event)
  slider.focus({preventScroll:true})
 }
 drag=null
}
plot.onlostpointercapture=()=>{drag=null}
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
 const filterHint=preview?'Search '+({changes:'changes',selected:'included files',all:'all files',omitted:'skipped files'})[mode]:'Search all files'
 search.placeholder=filterHint
 search.setAttribute('aria-label',preview?filterHint:'Search all test paths')
 const inScope=d=>mode==='all'||(mode==='changes'?changed(d):included(d)===(mode==='selected'))
 filtered=files.filter(d=>inScope(d)&&
  (!project.value||project.value===d.project)&&(!needle||d.file.toLowerCase().includes(needle)))
 const val=d=>order==='distance'?(d.distance<0?Infinity:d.distance):order==='reason'?reasonLabel(projectedReason(d)):d[order]
 filtered.sort((a,b)=>{
  const l=val(a),r=val(b)
  return l===r?a.file.localeCompare(b.file,'en'):direction*(l<r?-1:1)
 })
 for(const b of sorters){
  if(!b.dataset.label)b.dataset.label=b.textContent
  b.innerHTML=(preview&&b.dataset.sort==='reason'?'Recorded → Trial':b.dataset.label)+svg(order===b.dataset.sort?'sort':'switch')
  if(order===b.dataset.sort)b.parentNode.setAttribute('aria-sort',direction===1?'ascending':'descending')
  else b.parentNode.removeAttribute('aria-sort')
 }
 const start=page*limit, end=Math.min(start+limit,filtered.length)
 rows.innerHTML=filtered.slice(start,end).map(d=>{
  const filename=leaf(d.file),path=d.file.slice(0,d.file.length-filename.length)
  const outcome=projectedReason(d),delta=changed(d)?(d.run?'removed':'added'):''
  const badge=delta?'<small class="change-tag">'+(d.run?'Removed':'Added')+'</small>':''
  const explanation=delta?'<span>'+reason(d)+'</span>'+svg('arrow')+'<b>'+reasonLabel(outcome)+'</b>':
   svg(outcome==='edited'?'edit':included(d)?'flag':'minus')+reasonLabel(outcome)
  return '<tr class="'+(included(d)?'run':'unrun')+' '+delta+'" data-row="'+byFile.get(d.file)+'">'+
    '<td><button class="open-file" aria-label="Inspect '+escapeText(d.file)+'">'+badge+'<span><b>'+escapeText(path)+'</b>'+escapeText(filename)+'</span></button></td>'+
    '<td><span class="reason">'+explanation+'</span></td>'+
    '<td><span class="hop">'+(d.distance===0?'0 hops':distance(d.distance))+'</span></td>'+
    '<td><span class="score" title="'+precise(d.score)+'"><i class="track" aria-hidden="true"><b style="width:'+(d.score/maximum*100)+'%"></b></i>'+score(d.score)+'</span></td>'+
    '<td>'+svg('chev')+'</td></tr>'
 }).join('')
 for(const row of rows.children){
  const i=row.dataset.row
  row.onmouseenter=row.onfocusin=()=>active(i,true)
  row.onmouseleave=row.onfocusout=()=>active(i,false)
  row.onclick=()=>fileDetails(files[i])
 }
 const noDelta=mode==='changes'&&!preview.added.length&&!preview.removed.length
 byId('empty').hidden=!!filtered.length
 if(!filtered.length){
  byId('empty').querySelector('h3').textContent=noDelta?'No files would change':'No matching files'
  byId('empty').querySelector('p').textContent=noDelta?'Use Fewer or More to move to the next score.':'Try a different path or project.'
  byId('reset').textContent=noDelta?'Show the selection':'Reset filters'
 }
 byId('range').textContent=filtered.length===1?'1 file':filtered.length?num(start+1)+'–'+num(end)+' of '+num(filtered.length)+' files':'0 files'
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
 '<p>Drag the cutoff or use the arrow keys on its slider. Fewer and More move to the next score that changes the selection. The calculation uses unrounded scores and keeps ties together. Press Escape to restore the recorded run.</p>'+
 '<p>Distance counts the shortest chain of runtime imports from a test to an edited file. Zero means the test changed. “No path” means the scanner found no static connection.</p>'+
 '<p class="foot">The run covered only the selection. It established no safe head and did not audit the other 1,315 files.</p>'
}
function fileDetails(d){
 const explanation=d.reason==='edited'?'This test was edited in the pull request, so the selector included it automatically.':
  d.reason==='mandatory'?'Project policy requires this test at every cutoff.':
  d.run?'Its model score met the cutoff, so Bun included it in the selected batch.':'Its model score was below the cutoff. This file has no test result from the run.'
 const outcome=projectedReason(d)
 const why=outcome==='edited'?'Edited tests always run.':outcome==='mandatory'?'Mandatory tests always run.':
  d.score===cutoff?'The score equals the trial cutoff. Equality includes the file.':
  included(d)?'The score is above the trial cutoff.':'The score is below the trial cutoff.'
 const comparison=preview?'<section class="file-trial"><h3>Simulation · '+(included(d)?'Would run':'Would skip')+'</h3><p>'+why+'</p>'+facts([
  ['Recorded reason',reason(d)],['Trial reason',reasonLabel(outcome)],['Model score',precise(d.score)],['Trial cutoff',precise(cutoff)]])+
  '<p>No tests were started by this simulation.</p></section><h3>Recorded run</h3>':''
 panel(preview?'TEST FILE':d.run?'SELECTED FILE':'UNSELECTED FILE',leaf(d.file),
   '<p><code>'+escapeText(d.file)+'</code></p>'+comparison+facts([
   ['Execution',d.run?'Ran in the selected batch':'Not run'],['Reason',reason(d)],['Project',d.project],
   ['Import distance',d.distance===0?'0 hops · edited':distance(d.distance)],['Model score',precise(d.score)],['Cutoff',precise(plan.threshold)]])+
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
search.oninput=()=>setScope(preview?mode:'all')
project.onchange=()=>setScope(preview?mode:'all')
byId('reset').onclick=()=>{
 search.value='';project.value=''
 const same=preview&&!preview.added.length&&!preview.removed.length
 setScope(preview&&!same?mode:'selected');search.focus()
}
function turn(delta){
 page+=delta; render()
 document.querySelector('.tools').scrollIntoView({block:'start'})
 rows.querySelector('button')?.focus({preventScroll:true})
}
byId('prev').onclick=()=>turn(-1)
byId('next').onclick=()=>turn(1)
document.addEventListener('keydown',e=>{
 if(drawer.open||e.ctrlKey||e.metaKey||e.altKey)return
 if(e.key==='Escape'&&preview){
  if(document.activeElement===search&&search.value)return
  e.preventDefault();resetCutoff()
 }
 if(e.key==='/'&&document.activeElement!==search){e.preventDefault();search.focus();search.select()}
})
new ResizeObserver(graph).observe(plot)
render();graph()
