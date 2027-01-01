// Optional local inspection. Its required checks are independent of the
// predictive Bun file choices, including any current cutoff simulation.
const factory=JSON.parse(byId('factory-data').textContent)
if(factory){
 const checks=[...factory.checks].sort((a,b)=>a.status.localeCompare(b.status)||
   a.source.localeCompare(b.source)||a.job.localeCompare(b.job)||a.id.localeCompare(b.id))
 const blocked=checks.filter(row=>row.status==='blocked'), pending=checks.length-blocked.length
 const opener=byId('factory-open')
 byId('factory-count').textContent=num(checks.length)+' checks'
 byId('factory-state').textContent=num(blocked.length)+' blocked'
 opener.hidden=false
 opener.onclick=()=>{
  drawer.classList.add('factory-panel')
  const hold=blocked[0]
  panel('LOCAL FACTORY · '+escapeText(factory.oid.slice(0,8)),num(checks.length)+' required checks',
   '<p>The factory abstained. Verification was not requested and no safe head was established. The five-file Bun run is separate.</p>'+
   '<section class="blocker"><h3>'+svg('pause')+'Hosted runner required</h3>'+
   '<p>'+escapeText(factory.message)+' '+escapeText(factory.remedy)+'</p>'+
   '<code>'+escapeText(hold.source)+' · '+escapeText(hold.job)+'</code></section>'+
   '<details class="revision"><summary>Revision details'+svg('chev')+'</summary>'+facts([
    ['Repository',factory.repo],['Line',factory.line],['Sequence',factory.seq],['Decision time',factory.at],
    ['Commit',factory.oid],['Decision ID',factory.decision],['Step ID',factory.step]
   ])+'</details>'+
   '<div class="check-tabs" role="group" aria-label="Check status">'+
    [['all','All',checks.length],['blocked','Blocked',blocked.length],['pending','Pending',pending]].map(([scope,label,n])=>
      '<button data-check-scope="'+scope+'" aria-pressed="'+(scope==='all')+'">'+label+' <span>'+num(n)+'</span></button>'
    ).join('')+'</div>'+
   '<label class="search check-search">'+svg('search')+'<input type="search" id="check-query" placeholder="Search path, job, unit or check ID" aria-label="Search required checks" autocomplete="off" spellcheck="false"></label>'+
   '<div class="check-info" role="status" id="check-info"></div><div id="check-list"></div>'+
   '<button id="check-clear" hidden>Clear search</button>')
  const query=byId('check-query'), list=byId('check-list')
  const filters=[...drawer.querySelectorAll('[data-check-scope]')]
  let scope='all'
  // Each check has its own identifier, even when many share a source and job.
  const entries=checks.map(row=>{
   const item=document.createElement('details')
   item.className='check '+row.status
   item.innerHTML='<summary><span><strong>'+escapeText(row.job)+'</strong><code>'+escapeText(row.id.slice(0,8))+'</code>'+
    '<small>'+escapeText(row.source)+'</small></span><b>'+(row.status==='blocked'?'Blocked':'Pending')+'</b>'+svg('chev')+'</summary>'
   item.addEventListener('toggle',()=>{
    if(item.open&&item.children.length===1){
     item.insertAdjacentHTML('beforeend',facts([['Reason',row.reason],['Unit',row.unit],['Evidence',row.evidence],['Check ID',row.id]]))
    }
   })
   list.append(item)
   return {item,status:row.status,text:[row.job,row.source,row.unit,row.id,row.reason].join(' ').toLowerCase()}
  })
  function showChecks(){
   const text=query.value.trim().toLowerCase()
   let count=0
   for(const row of entries){
    const match=(scope==='all'||row.status===scope)&&row.text.includes(text)
    row.item.hidden=!match
    if(match)count++
   }
   byId('check-info').textContent=count?num(count)+' of '+num(checks.length)+' required checks':'No checks match this search.'
   byId('check-clear').hidden=!!count
  }
  for(const button of filters)button.onclick=()=>{
   scope=button.dataset.checkScope
   for(const other of filters)other.setAttribute('aria-pressed',String(other===button))
   showChecks()
  }
  query.oninput=showChecks
  byId('check-clear').onclick=()=>{query.value='';showChecks();query.focus()}
  showChecks()
 }
 drawer.addEventListener('close',()=>drawer.classList.remove('factory-panel'))
}
