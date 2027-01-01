// The frozen inspection is independent of the Bun selection and its simulator.
const factory=JSON.parse(byId('factory-data').textContent)
if(factory){
 // A single job can now contribute checks from many matrix cells. Mark
 // only ambiguous jobs, and only when a matching inventory supplies IDs.
 const jobKey=row=>JSON.stringify([row.source,row.job])
 const matrices=new Map()
 for(const row of [...factory.checks,...factory.excluded]){
  if(!row.matrix)continue
  const key=jobKey(row)
  if(!matrices.has(key))matrices.set(key,new Set())
  matrices.get(key).add(row.matrix)
 }
 const byOrigin=(a,b)=>a.source.localeCompare(b.source)||a.job.localeCompare(b.job)||a.id.localeCompare(b.id)
 const checks=[...factory.checks].sort((a,b)=>a.status.localeCompare(b.status)||byOrigin(a,b))
 const excluded=[...factory.excluded].sort(byOrigin)
 const blocked=checks.filter(row=>row.status==='blocked'), pending=checks.length-blocked.length
 const states={blocked:'Blocked',pending:'Pending',excluded:'Excluded'}
 const labels={
  runs_on:'Runner',deployment_environment:'Deployment environment',unsupported_setup:'Checkout setup',
  setup_toolchain_required:'Toolchain',write_permissions:'Write permissions',expression:'Expression',
  matrix:'Matrix',unsupported_action:'Unsupported action',reusable_workflow:'Reusable workflow',
  publish_step:'Publish step',needs_blocked:'Blocked prerequisite',needs_missing:'Missing prerequisite',
  requires_hosted_runner_temp:'Hosted directory'
 }
 // A check can have several blockers. Count it once per distinct reason.
 const reasons=row=>row.status==='blocked'?[...new Set(row.reason.split(',').map(s=>s.split(':')[0]))]:[]
 const counts=new Map()
 for(const check of blocked)for(const key of reasons(check))counts.set(key,(counts.get(key)||0)+1)
 const options=[...counts].sort((a,b)=>b[1]-a[1]||a[0].localeCompare(b[0]))
 const opener=byId('factory-open')
 byId('factory-count').textContent=num(checks.length)+' checks'
 byId('factory-state').textContent=num(blocked.length)+' blocked'
 opener.hidden=false
 opener.onclick=()=>{
  drawer.classList.add('factory-panel')
  const original=factory.profile==='Original inspection'
  const scopes=[['all','Required',checks.length],['blocked','Blocked',blocked.length],['pending','Pending',pending]]
  const info=[['Inspection',factory.profile],['Repository',factory.repo],['Line',factory.line],
   ['Sequence',factory.seq],['Decision time',factory.at],['Commit',factory.oid],
   ['Decision ID',factory.decision],['Step ID',factory.step]]
  if(excluded.length){
   scopes.push(['excluded','Excluded',excluded.length])
   info.push(['Platform',factory.platform],['Inventory digest',factory.inspection])
  }
  const saved=excluded.length?'<p class="inventory-note">Of '+num(checks.length+excluded.length)+' entries, '+
   num(excluded.length)+' were excluded by a trigger or condition. Open an excluded row to see its evidence.</p>':''
  const banner=original?'<h3>'+svg('pause')+'Hosted runner required</h3><p>'+escapeText(factory.message)+' '+
   escapeText(factory.remedy)+'</p><code>'+escapeText(blocked[0].source)+' · '+escapeText(blocked[0].job)+'</code>':
   '<h3>'+svg('pause')+num(blocked.length)+' blocked · '+num(pending)+' pending</h3>'+
   '<p>No factory checks ran. The five-file Bun run is separate.</p>'+
   '<div class="hold-bar" aria-hidden="true"><i style="width:'+(blocked.length*100/checks.length)+'%"></i></div>'
  panel('LOCAL FACTORY · '+escapeText(factory.oid.slice(0,8))+' · '+escapeText(factory.profile),num(checks.length)+' required checks',
   '<p>The factory abstained. Verification was not requested and no safe head was established.</p>'+
   '<section class="blocker">'+banner+'</section>'+saved+
   '<details class="revision"><summary>Revision details'+svg('chev')+'</summary>'+facts(info)+'</details>'+
   '<div class="check-tabs" role="group" aria-label="Check status">'+
    scopes.map(([scope,label,n])=>'<button data-check-scope="'+scope+'" aria-pressed="'+(scope==='all')+'">'+label+
      ' <span>'+num(n)+'</span></button>').join('')+'</div>'+
   '<label class="search check-search">'+svg('search')+'<input type="search" id="check-query" placeholder="Search job, path, reason or remedy" aria-label="Search workflow entries" autocomplete="off" spellcheck="false"></label>'+
   '<label id="check-filter">Blocker<select id="check-reason" aria-label="Filter by blocker"><option value="">All reasons</option>'+
   options.map(([key,count])=>'<option value="'+escapeText(key)+'">'+escapeText(labels[key]||key)+' ('+num(count)+')</option>').join('')+'</select></label>'+
   '<div class="check-info" role="status" id="check-info"></div><div id="check-list"></div>'+
   '<button id="check-clear" hidden>Clear filters</button>')
  const query=byId('check-query'), list=byId('check-list'), reason=byId('check-reason')
  const filters=[...drawer.querySelectorAll('[data-check-scope]')]
  let scope='all'
  const entries=[...checks,...excluded].map(row=>{
   const item=document.createElement('details'), keys=reasons(row)
   item.className='check '+row.status
   const cell=matrices.get(jobKey(row))?.size>1?'Matrix '+row.matrix.slice(0,8)+' · '+row.machine:''
   const detail=keys.length?keys.map(k=>labels[k]||k).join(' · '):row.step
   item.innerHTML='<summary><span><strong>'+escapeText(row.job)+'</strong><code>'+escapeText(row.id.slice(0,8))+'</code>'+
    '<small>'+escapeText(row.source)+'</small>'+(cell?'<small class="matrix-cell">'+escapeText(cell)+'</small>':'')+
    (detail?'<em>'+escapeText(detail)+'</em>':'')+
    '</span><b>'+states[row.status]+'</b>'+svg('chev')+'</summary>'
   item.addEventListener('toggle',()=>{
    if(!item.open||item.children.length!==1)return
    const fields=[['Reason',row.reason]]
    if(row.remedy)fields.push(['Remedy',row.remedy])
    if(row.step)fields.push(['Step',row.step],['Event',row.event],['Runner',row.machine],
     ['Condition',row.condition],['Matrix digest',row.matrix])
    if(row.conditionProof)fields.push(['Exclusion proof',row.conditionProof])
    if(row.status!=='excluded')fields.push(['Unit',row.unit===row.id?'No covering unit':row.unit],['Evidence',row.evidence])
    fields.push(['Check ID',row.id])
    item.insertAdjacentHTML('beforeend',facts(fields))
   })
   list.append(item)
   return {item,status:row.status,keys,text:[...Object.values(row),detail].join(' ').toLowerCase()}
  })
  function showChecks(){
   const text=query.value.trim().toLowerCase()
   let count=0
   for(const row of entries){
    const grouped=scope==='all'?row.status!=='excluded':row.status===scope
    const match=grouped&&(!reason.value||row.keys.includes(reason.value))&&row.text.includes(text)
    row.item.hidden=!match
    if(match)count++
   }
   const [,label,total]=scopes.find(s=>s[0]===scope)
   byId('check-info').textContent=count?num(count)+' of '+num(total)+' '+label.toLowerCase()+
    (scope==='excluded'?' entries':' checks'):'No checks match these filters.'
   byId('check-clear').hidden=!!count
  }
  function choose(next){
   scope=next
   for(const button of filters)button.setAttribute('aria-pressed',String(button.dataset.checkScope===scope))
   byId('check-filter').hidden=original||scope==='excluded'||scope==='pending'
   reason.value=''
   showChecks()
  }
  for(const button of filters)button.onclick=()=>choose(button.dataset.checkScope)
  query.oninput=showChecks
  reason.onchange=showChecks
  byId('check-clear').onclick=()=>{query.value='';reason.value='';showChecks();query.focus()}
  choose('all')
 }
 drawer.addEventListener('close',()=>drawer.classList.remove('factory-panel'))
}
