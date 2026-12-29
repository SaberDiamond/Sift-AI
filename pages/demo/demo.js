// Static walkthrough. Figures in USD millions from tests/test_scenario.py, Table C1.
const pilots = [
  {name:'Atlas', build:1.2, pass:.4, launch:.4, hit:.6, high:16, low:0},
  {name:'Beacon', build:1.4, pass:.5, launch:.6, hit:.5, high:8, low:1},
  {name:'Cedar Lane', build:.8, pass:.8, launch:.2, hit:.75, high:4, low:1}
]
const stages = ['Case','Consultant','Plan','Specialists','Financials','Decision']
const titles = ['Which pilot should we fund?', 'What matters most?', 'Review the investigation', 'Check the source figures', 'Compare the scenarios', 'Decision Brief']
const choices = ['Prioritize growth. Only spend on launch if the pilot succeeds.', 'Limit upfront spending. Protect the budget if the pilot fails.']
const scene = document.querySelector('#scene')
let step = 0, reached = 0, priority = 0, pass = 40
const money = value => '$' + value.toFixed(2) + 'M'
function compare() {
  return pilots.map((p,i) => {
    const chance = i === 0 ? pass/100 : p.pass
    const arr = chance * (p.hit * p.high + (1-p.hit) * p.low)
    const cost = p.build + chance * p.launch
    return {...p, arr, cost, net:arr-cost}
  })
}
function table(headings, rows) {
  return `<table><thead><tr>${headings.map(h=>'<th scope="col">'+h+'</th>').join('')}</tr></thead><tbody>${rows.map(([name,...values])=>`<tr><th scope="row">${name}</th>${values.map(v=>'<td>'+v+'</td>').join('')}</tr>`).join('')}</tbody></table>`
}
function inputs() {
  return table(['Table C1',...pilots.map(p=>p.name)],[
    ['Build',...pilots.map(p=>money(p.build))],
    ['Pilot pass',...pilots.map(p=>p.pass*100+'%')],
    ['Launch if passed',...pilots.map(p=>money(p.launch))],
    ['Target hit if launched',...pilots.map(p=>p.hit*100+'%')],
    ['Hit ARR',...pilots.map(p=>money(p.high))],
    ['Miss ARR',...pilots.map(p=>money(p.low))]
  ])
}
function results() {
  const rows = compare()
  const best = rows.reduce((a,b)=>a.net>b.net ? a : b)
  return table(['Pilot','Expected ARR','Expected cost','Net ARR proxy'],rows.map(p=>[p.name,money(p.arr),money(p.cost),money(p.net)])) +
    `<p><strong>${best.name}</strong> leads on the modeled proxy. Cedar Lane has the lowest build cost.</p>`
}
function finance(){
  return `<p>Table C1 · Simulated USD millions. Added annual recurring revenue (ARR) is measured two years after launch. This proxy subtracts one-time costs from expected added ARR. It cannot establish profit or ROI.</p>
    <div class="note"><label for="slider">Test Atlas pilot success <strong id="prob">${pass}%</strong></label>
    <input id="slider" type="range" min="0" max="100" value="${pass}">
    <button id="restore">↺ Restore source assumption (40%)</button></div>
    <div id="results" aria-live="polite">${results()}</div>
    <details><summary>How Data calculates this</summary><p>Expected ARR = pilot pass probability × (target hit probability × hit ARR + miss probability × miss ARR). Expected cost = build + pilot pass probability × launch. A failed pilot adds no revenue or launch spend.</p>${inputs()}</details>`
}
function decision(){
  const pick = compare().reduce((a,b)=>priority ? (a.build<b.build?a:b) : (a.net>b.net?a:b)).name
  return `<div class="final"><strong>Conditional · Pilot ${pick}</strong><br>${priority ?
    'Cedar Lane puts the least capital at risk before customer demand is known.' :
    pick==='Atlas' ? 'Atlas offers the strongest modeled upside if the team can absorb the upfront build cost.' :
    'At this lower pilot success assumption, Cedar Lane overtakes Atlas and needs less upfront spending.'}</div>
    <p>${pass===40?'Base simulation':'What-if simulation with Atlas pilot success changed to '+pass+'%'} · ${priority?'Budget protection':'Growth'} priority</p>
    ${results()}
    <h3>Why the choice is conditional</h3>
    <p>Beacon requires the largest initial investment. Cedar Lane limits exposure, while Atlas depends heavily on pilot success. A weak pilot could leave build costs unrecovered.</p>
    <p>Test onboarding with prospective customers before launch. The simulated interviews flag setup friction but cannot establish willingness to pay.</p>
    <details><summary>Evidence · Pilot economics, Table C1</summary>${inputs()}<p>The original assumptions are shown above. Any slider change affects only this browser scenario.</p></details>
    <details><summary>Evidence · Customer interviews</summary>Simulated feedback highlights confusing setup. It does not identify a preferred pilot or validate real demand.</details>
    <p>This scripted example favors the highest modeled proxy for growth or the lowest build cost for budget protection. The reviewer makes the final decision.</p>`
}
function content(){
  switch(step){
    case 0:return `<p>You lead a product team with funding for one pilot. Compare Atlas, Beacon and Cedar Lane on growth potential, launch costs and customer needs.</p>
      <blockquote><strong>You</strong><br>Which product should we pilot first? We can fund only one.</blockquote>
      <h3>Two fictional attachments</h3><p>Pilot economics.txt · Build costs, launch conditions and revenue scenarios<br>Customer interviews.md · Simulated feedback on setup</p>`
    case 1:return `<blockquote><strong>Consultant</strong><br>Should we prioritize growth potential or limit upfront spending?</blockquote>
      <fieldset><legend>Choose your reply</legend>${choices.map((s,i)=>`<label><input type="radio" name="priority" value="${i}" ${i===priority?'checked':''}>${s}</label>`).join('')}</fieldset>
      <p>The brief will use your priority. All three options share the same launch rule.</p>`
    case 2:return `<div class="note"><strong>Case brief</strong><br>${choices[priority]} Compare all three pilots and flag gaps in customer evidence.</div>
      <h3>Consultant’s proposal</h3><ol class="plan"><li>Documents finds the assumptions in Table C1.</li><li>Data compares the pilots after you check the figures.</li><li>Documents retrieves the interview notes.</li><li>Customer Insights checks for adoption concerns.</li></ol>
      <p>This approval advances a scripted example. No case data is sent to an AI service.</p>`
    case 3:return `<p><strong>Documents · Retrieved</strong> &nbsp; Pilot economics.txt, Table C1</p>${inputs()}
      <p><strong>Customer Insights · Reviewed</strong><br>Simulated interviews flag confusing setup. The evidence cannot establish a preference between the pilots.</p>
      <p><strong>Data · Waiting for review</strong><br>Build costs are paid once. A failed pilot means no launch spending and no added ARR.</p>
      <label><input type="checkbox" id="confirm">Use these simulated inputs for the comparison.</label>`
    case 4:return finance()
    case 5:return decision()
  }
}
function show(n,focus=true){
  if(n===3) reached=3
  step=n
  reached=Math.max(n,reached)
  document.querySelector('#steps').innerHTML=stages.map((s,i)=>`<li><button aria-label="${i+1}. ${s}" data-step="${i}" ${i===step?'aria-current="step"':''} ${i>reached?'disabled':''}>0${i+1} <span> · ${s}</span></button></li>`).join('')
  const actions=['Ask the Consultant','Review plan','Approve demo plan','Compare pilots','Open Decision Brief','Try another priority']
  scene.innerHTML=`<span class="tag">${stages[n]} · ${n+1} of 6</span><h1 tabindex="-1">${titles[n]}</h1>${content()}
    <div class="actions">${n?'<button id="back">← Back</button>':''}<button id="next" class="btn" ${n===3?'disabled':''}>${actions[n]} →</button></div>`
  if(focus){scene.querySelector('h1').focus({preventScroll:true});window.scrollTo(0,0)}
}
document.querySelector('#steps').onclick=e=>{
  const b=e.target.closest('button')
  if(b && !b.disabled) show(Number(b.dataset.step))
}
document.querySelector('#reset').onclick=()=>{priority=0;pass=40;reached=0;show(0)}
function update(value){
  pass=value
  document.querySelector('#prob').textContent=pass+'%'
  document.querySelector('#results').innerHTML=results()
}
scene.oninput=e=>{
  if(e.target.id==='slider') update(Number(e.target.value))
  if(e.target.name==='priority'){priority=Number(e.target.value);pass=40;reached=1;show(1,false);scene.querySelector(':checked').focus()}
  if(e.target.id==='confirm') document.querySelector('#next').disabled=!e.target.checked
}
scene.onclick=e=>{
  if(e.target.id==='restore'){document.querySelector('#slider').value=40;update(40)}
  if(e.target.id==='back') show(step-1)
  if(e.target.id==='next'){
    if(step===5){reached=1;pass=40;show(1)}
    else show(step+1)
  }
}
show(0,false)
