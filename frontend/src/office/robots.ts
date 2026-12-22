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

// One featured gesture at a time. The scene clock stops on pause.
const breaks:Record<Role,[number,number]>={
  research:[0,4],document:[4,9],customer_insights:[9,13],consultant:[13,17],data:[17,20],
}
export function idleGesture(id:Role,time:number){
  const [start,end]=breaks[id],t=time%21
  const edge=Math.max(0,Math.min(1,(t-start)/1.15,(end-t)/1.15))
  return edge*edge*(3-2*edge)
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
  const arms:Group[]=[],feet:Group[]=[],thighs:Group[]=[]
  s.pool(root,0,0,2.25,1.35,'#331648bc',boss?-.064:.031)
  s.pool(root,0,0,1.32,.68,'#251343cf',boss?-.063:.032)
  const torso=group(root,0,.875)
  const head=group(torso,0,.87)
  // The visor tilts toward the elevated camera.
  const eyes=group(head,0,0,.512)
  for(const i of [-1,1]){
    const foot=group(legs,i*.215,0,i*side*.064)
    feet.push(foot)
    const thigh=group(legs,i*.215,.90,.29)
    box(thigh,cream,0,0,0,.34,.31,.77,.38)
    thigh.visible=false
    thighs.push(thigh)
    box(foot,ink,0,.102,.054,.36,.16,.49,.37)
    box(foot,cream,0,.235,.025,.36,.39,.46,.39)
    drum(foot,ink,0,.429,0,.114,.21)
    const arm=group(torso,i*.48,.16)
    arms.push(arm)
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
  // Anchor at the palm. The wrist cancels shoulder rotation so a raised
  // forearm doesn't tip the drink or rotate the tablet through the hand.
  const hand=id==='document'?1:0
  const wrist=group(arms[hand],0,-.49,.02)
  const prop=group(wrist)
  const coffee=group(wrist)
  const letters=group(root,0,2.4,0)
  if(id==='research'){
    ring(prop,ink,0,.34,.06,.184)
    box(prop,ink,0,.057,.06,.065,.28,.067)
    const cup=group(coffee,.244,0,.105)
    drum(cup,cream,0,0,0,.153,.29,.86)
    drum(cup,'#804632',0,.144,0,.138,.009)
    drum(cup,'#a488da',0,-.018,0,.149,.065,.97)
    ring(cup,cream,-.158,0,0,.092)
  }else if(!boss){
    const pad=group(prop,side*.098,.062,.164,-side*.19)
    box(pad,ink,0,0,0,.41,.49,.06,.12)
    box(pad,glow(color),0,0,.035,.325,.405,.018)
    panel(pad,s.art('badge'+id,100,100,c=>symbol(c,id)),0,0,.049,.28,.28)
    // Thumb wraps the near edge of the bezel.
    ball(pad,ink,-side*.178,-.076,.037,.093,.141,.079)
    if(id==='document'){
      const zed=s.art('sleep',96,96,c=>{
        c.font='bold 76px Arial';c.strokeStyle='#584480';c.lineWidth=10
        c.strokeText('Z',23,75);c.fillStyle='#fff8e5';c.fillText('Z',23,75)
      })
      for(let i=0;i<3;i++)panel(letters,zed,0,0,0,.3,.3)
    }
  }
  head.rotation.x=-.214
  return {root,wrist,prop,coffee,letters,pose(time:number,phase:number,walk=0,stride=0,work=0,present=0,wave=0,sit=0,receive=0,thinking=0,rest=false,still=false){
    const idle=rest&&!still?idleGesture(id,time):0
    const nap=id==='document'?idle:0
    const sipping=rest&&id==='research'
    if(sipping)sit=1
    time*=1+phase*.024
    const nod=Math.pow(Math.max(0,Math.sin(time*1.51+phase)),8)
    const listen=sit*nod
    const gesture=Math.sin(time*2.8)
    // Raise the hips before backing onto the cushion. Feet stay forward.
    const lift=Math.min(1,sit*3.6)
    feet.forEach((foot,i)=>{
      const swing=(i?1:-1)*Math.sin(stride)*walk
      foot.position.z=(1-sit)*(i?1:-1)*side*.064+swing*.159+.69*sit
      thighs[i].visible=sit>.01
      thighs[i].scale.z=Math.max(.01,sit)
      thighs[i].position.z=.29*sit
      foot.position.y=Math.max(0,(i?1:-1)*Math.cos(stride))*walk*.108+.40*lift
      foot.rotation.x=swing*.32
      arms[i].rotation.x=-.32+swing*.67-work*(.64+.22*Math.sin(time*5+i))
      arms[i].rotation.z=(i?1:-1)*((boss&&i?1.27:.32)+(i?wave*(boss?.32:1.62):0)+.046*Math.sin(time*1.3+phase))
      arms[i].rotation.x-=sit*.71+listen*.31
      if(boss){
        arms[i].rotation.z+=present*(i?.21+.29*gesture:-.17-.18*nod)
        arms[i].rotation.x-=present*(i?.47+.42*Math.cos(time*2.8):.65*nod)
      }
    })
    head.rotation.x=-.214+work*(.35+.081*Math.sin(time*4))+wave*.13
    torso.position.y=.875+.055*walk*Math.abs(Math.sin(stride))+.023*Math.sin(time*1.94+phase)
    torso.position.y+=lift*.52-.11*sit+.024*present*gesture
    torso.rotation.y=.086*present*Math.sin(time*1.2)
    head.rotation.x+=listen*.18+present*nod*.14
    const scan=id==='research'?.32:id==='customer_insights'?.15:.07
    head.rotation.y=.095*Math.sin(time*.83+phase)+work*scan*Math.sin(time*2.2)
    head.rotation.y+=present*.55*Math.sin(time*1.09)+sit*(side*.23+.195*Math.sin(time*.95+phase))
    if(id==='customer_insights')arms[1].rotation.z+=work*1.79
    if(id==='document'){
      arms[0].rotation.x-=work*.52*nod
      arms[0].rotation.z+=work*.66*nod
    }
    if(id==='data'){
      head.rotation.x+=work*.17*(1+gesture)
      arms[1].rotation.z+=work*(.58+.36*gesture)
    }
    // Lean into the monitor, then glance back at the handheld tool.
    torso.rotation.x=work*(.105+.046*gesture)+.08*thinking
    torso.rotation.y+=work*side*(.16+.12*Math.sin(time*1.78+phase))
    head.rotation.x+=.19*thinking+.17*receive+.12*work*nod
    if(boss){
      head.rotation.y+=.36*thinking-.31*receive
      arms[1].rotation.z-=.84*thinking+.55*receive
      arms[0].rotation.x-=.95*receive+.54*thinking
    }else{
      const tap=work*Math.pow(Math.max(0,Math.sin(time*3.7+phase)),4)
      if(id==='customer_insights'){
        arms[1].rotation.z+=.34*work*gesture
      }
      if(id==='data')arms[1].rotation.x-=.49*tap
    }
    if(boss){
      head.rotation.y+=idle*.56*Math.sin(time*1.75)
      arms[0].rotation.z-=idle*.84
      torso.rotation.y+=idle*.16
    }else{
      const grip=arms[hand]
      // Keep the carrying arm forward. Acknowledge assignments with the free arm.
      if(hand===1)arms[0].rotation.z-=wave*1.44
      grip.rotation.z=(hand?1:-1)*(.28+.09*gesture+.12*work)
      const read=id==='customer_insights'?idle:0
      grip.rotation.x=-.67+.22*walk*Math.sin(stride)-.46*sit-.17*listen
        -work*(id==='research'?.61+.19*gesture:.5+.22*Math.sin(time*3+phase))-.73*read
      prop.rotation.set(-.16-.16*sit-.91*read-.19*work*nod,
        id==='document'?work*.24*gesture:0,id==='research'?-.13*work*gesture:-.12*work*nod)
      if(id==='research'){
        grip.rotation.x=sipping?-1.19-.63*idle:grip.rotation.x
        grip.rotation.z=sipping?-.17+.26*idle:grip.rotation.z
        coffee.rotation.x=-.35*idle
        head.rotation.x+=.09*idle
      }
      if(id==='data')arms[1].rotation.z+=idle*1.28
      head.rotation.y-=.35*read
      head.rotation.x+=.38*read+.43*nap
      torso.rotation.x+=.105*nap
    }
    wrist.quaternion.copy(arms[hand].quaternion).invert()
    prop.visible=!boss&&!sipping
    coffee.visible=sipping
    letters.visible=nap>.01
    if(letters.visible){
      letters.rotation.y=-root.rotation.y
      letters.children.forEach((letter,i)=>{
        const f=(time*.57+i/3)%1
        letter.position.set(.43+.29*f+.06*Math.sin(time*3+i),-.2+.91*f,.17)
        letter.scale.setScalar((.29+.19*f)*Math.sin(f*Math.PI)*nap)
      })
    }
    head.rotation.z=.13*nap+(id==='customer_insights'?.14*work*gesture:0)+.04*Math.cos(time*.93+phase)
    eyes.scale.y=(1-.92*nap)*(1+wave*.25-work*.24+present*.14*gesture-listen*.28)*Math.min(1,.06+Math.abs(((time+phase)%4.79)-2.4)*13)
  }}
}
