import {Group} from 'three'
import {group,Studio,cream,ink,mint} from './studio.ts'
import type {Member,Role} from './team.ts'

export function symbol(ctx:CanvasRenderingContext2D,id:Role){
  ctx.lineWidth=9;ctx.strokeStyle='white';ctx.lineCap='round';ctx.lineJoin='round'
  if(id==='consultant'){
    ctx.lineWidth=14
    ctx.strokeStyle=mint;ctx.stroke(new Path2D('M85 25 60 12Q50 6 40 12L17 25Q0 35 17 45L50 63'))
    ctx.strokeStyle='#d5beff';ctx.stroke(new Path2D('M15 75 40 88Q50 94 60 88L83 75Q100 65 83 55L50 37'))
  }else ctx.stroke(new Path2D({
    research:'M66 41A25 25 0 1 1 16 41A25 25 0 1 1 66 41M60 60L84 84',
    data:'M20 78V60M40 78V42M60 78V51M80 78V20',
    document:'M24 16H61L78 33V85H24ZM40 46H62M40 63H62',
    customer_insights:'M18 19H82V67H49L28 84V67H18ZM35 42H36M50 42H51M65 42H66'
  }[id]))
}

export function makeRobot(s:Studio,member:Member){
  const {box,ball,glow,drum,ring,panel}=s
  const {id,color,x,z}=member
  const boss=id==='consultant',side=x<0?1:-1
  const lights=boss?mint:color
  const root=new Group()
  root.position.set(x,boss?.14:.04,z)
  root.rotation.y=boss?.14:side*.36
  root.scale.setScalar(boss?1.25:.93)
  const enamel=boss?'#514396':color
  const legs=group(root)
  const torso=group(root,0,.875)
  const head=group(torso,0,.87)
  // The visor tilts toward the elevated camera.
  const eyes=group(head,0,0,.512)
  for(const i of [-1,1]){
    const foot=group(legs,i*.215,0,i*side*.064)
    box(foot,ink,0,.102,.054,.36,.16,.49,.37)
    box(foot,cream,0,.235,.025,.36,.39,.46,.39)
    drum(foot,ink,0,.429,0,.114,.21)
    const arm=group(torso,i*.48,.16)
    arm.rotation.z=i*(boss&&i===1?1.27:.32)
    arm.rotation.x=-.32
    ball(arm,enamel,0,0,0,.31)
    box(arm,cream,0,-.225,0,.273,.48,.315,.42)
    drum(arm,ink,0,-.405,0,.127,.09)
    ball(arm,ink,0,-.49,.02,.24,.25,.28)
    const cup=group(head,i*.672,0,0)
    cup.rotation.z=-i*Math.PI/2
    drum(cup,enamel,0,0,0,.313,.19)
    drum(cup,glow(lights),0,.102,0,.245,.068)
    drum(cup,enamel,0,.148,0,.19,.058)
    if(!boss)box(eyes,glow('#ccffff'),i*.228,0,0,.083,.202,.035,.48)
  }
  if(boss){
    const smile=s.art('happy',300,100,c=>{
      c.strokeStyle=mint;c.lineWidth=21;c.lineCap='round'
      c.stroke(new Path2D('M35 70Q60 -12 94 70 M206 70Q235 -12 265 70'))
    })
    panel(eyes,smile,0,0,0,.854,.338)
    drum(head,ink,-.55,.46,0,.028,.42)
    ball(head,glow(mint),-.55,.69,0,.104)
  }
  box(torso,ink,0,-.3,0,.68,.27,.57,.35)
  box(torso,cream,0,0,0,.86,.83,.69,.32)
  drum(torso,ink,0,.411,0,.244,.2)
  box(torso,enamel,0,0,.341,.431,.398,.08,.22)
  panel(torso,s.art('badge'+id,100,100,c=>symbol(c,id)),0,0,.387,.36,.36)
  box(head,cream,0,0,0,1.369,1.013,.983,.415)
  box(head,enamel,0,0,.362,1.244,.849,.262,.397)
  box(head,'#14132f',0,0,.396,1.195,.798,.22,.397)
  box(head,glow('#696689'),-.17,.318,.496,.401,.015,.012)
  if(id==='research'){
    ring(torso,ink,-.694,-.04,.429,.19)
    box(torso,ink,-.69,-.332,.429,.062,.23,.067)
  }else if(!boss){
    const pad=group(torso,side*.655,-.211,.367,-side*.365)
    pad.rotation.x=-.34
    box(pad,ink,0,0,0,.41,.49,.06,.12)
    box(pad,glow(color),0,0,.035,.325,.405,.018)
    panel(pad,s.art('badge'+id,100,100,c=>symbol(c,id)),0,0,.049,.28,.28)
  }
  head.rotation.x=-.214
  return {root,pose(time:number,phase:number){
    torso.position.y=.875+.023*Math.sin(time*1.94+phase)
    head.rotation.y=.095*Math.sin(time*.83+phase)
    head.rotation.z=.04*Math.cos(time*.93+phase)
    eyes.scale.y=Math.min(1,.06+Math.abs(((time+phase)%4.79)-2.4)*13)
  }}
}
