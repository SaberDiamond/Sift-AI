// Offline browser fixture. Serves only built assets and fictional cases. No upstream proxy.
import {createServer} from 'node:http'
import {readFile} from 'node:fs/promises'
const brief = {
  problem:'Late shift notifications', primary_objective:'Reduce missed starts.',
  success_criteria:['Fewer missed starts'], secondary_objectives:[], constraints:[],
  assumptions:['Schedules are up to date.'], available_evidence:[],missing_evidence:['Baseline'],
  strategy:{general:{},consultant:{},research:{},document:{},data:{},customer_insights:{}},
}
const c={conversation:[],case_id:'example',status:'clarifying',version:1,brief,
  questions:[{question:'Which shift should we focus on?',fallback:'Include all shifts.'}],
  review_flags:[{field:'assumptions[0]',reason:'percentage',action:'removed'}],requires_numerical_review:true}
let created=false
const server=createServer(async(req,res)=>{
  const url=req.url
  const json=(data,status=200)=>{res.writeHead(status,{'Content-Type':'application/json'});res.end(JSON.stringify(data))}
  if(url==='/no-webgl'){
    // Block only WebGL initialization in this isolated preview, never in the app.
    const page=await readFile(new URL('../dist/index.html',import.meta.url),'utf8')
    res.writeHead(200,{'Content-Type':'text/html'})
    return res.end(page.replace('<head>',`<head><script>
      const original=HTMLCanvasElement.prototype.getContext
      HTMLCanvasElement.prototype.getContext=function(kind,...rest){
        return kind.startsWith('webgl')?null:original.call(this,kind,...rest)
      }
      history.replaceState(null,'','/')
    </script>`))
  }
  if(url==='/sizes'){
    res.writeHead(200,{'Content-Type':'text/html'})
    return res.end('<style>iframe{border:0;transform-origin:top left;position:absolute}</style>'+
      '<iframe width="1280" height="920" src="/" style="transform:scale(.62)"></iframe>'+
      '<iframe width="390" height="900" src="/" style="left:810px;transform:scale(.67)"></iframe>')
  }
  if(url.startsWith('/api/')){
    if(req.method==='GET'){
      if(url==='/api/companies')return json([])
      if(url.startsWith("/api/intake/"))return json(null)
      if(url==='/api/cases')return json(created?[{...c,title:c.brief.problem,updated_at:new Date()}]:[])
      if(url==='/api/cases/example/activity')return json({events:[],pending:[]})
      return url==='/api/cases/example'?json(c):json({},404)
    }
    let text=''
    for await(const chunk of req)text+=chunk
    const data=JSON.parse(text)
    if(url==='/api/cases' && req.headers['idempotency-key']){
      created=true
      c.conversation=[{version:1,kind:'description',text:data.case,questions:c.questions}]
      return json(c)
    }
    if(data.version!==c.version||c.status==='approved')return json({},409)
    if(url.endsWith('/approve') && data.approve && data.confirm_numerical_review && data.accept_assumptions)c.status='approved'
    else if(url.endsWith('/brief')||url.endsWith('/answers')){
      c.status='review'
      if(data.brief)c.brief=data.brief
    }else return json({},422)
    c.questions=[]
    c.version++
    c.conversation.push({kind:data.approve?'approval':data.brief?'correction':'answer',
      text:data.answer,version:c.version,questions:[]})
    return json(c)
  }
  const file=/^\/(assets\/[\w-]+\.(js|css)|office\.svg|sift\.svg)$/.test(url)?url:'/index.html'
  try{
    const content=await readFile(new URL('../dist'+file,import.meta.url))
    res.setHeader('Content-Type',{'js':'text/javascript','svg':'image/svg+xml','css':'text/css','html':'text/html'}[file.split('.').pop()])
    res.end(content)
  }catch{res.writeHead(404);res.end()}
})
server.listen(5184,'127.0.0.1',()=>console.log('Offline test only: http://127.0.0.1:5184/sizes'))
