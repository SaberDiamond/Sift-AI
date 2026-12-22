import {AdditiveBlending,Group} from 'three'
import {group,cream,ink,mint,oak,Studio,violet} from './studio.ts'
import {symbol} from './robots.ts'
import {seat,tableZ} from './movement.ts'
import {team,type Member} from './team.ts'

export function furnishings(s:Studio){
  const {box,ball,drum,glow,pool,panel,ring}=s
  function plant(parent:Group,x:number,y:number,z:number,size:number){
    const p=group(parent,x,y,z)
    p.scale.setScalar(size)
    drum(p,cream,0,.29,0,.335,.58,.76)
    drum(p,'#553c38',0,.584,0,.307,.02)
    for(let j=0;j<12;j++){
      const leaf=group(p,0,.54,0,j*2.399)
      const h=.96-j*.041
      const stem=group(leaf,0,0)
      stem.rotation.z=.22+j*.091
      ball(stem,['#25665b','#51a478','#95bb59','#34876e'][j%4],0,h*.72,0,.232,h*1.3,.092)
    }
    pool(p,0,0,1.45,1.22)
  }
  function mug(p:Group,x:number,y:number,z:number,c=cream){
    drum(p,c,x,y+.124,z,.121,.245,.84)
    drum(p,'#723e25',x,y+.25,z,.1,.01)
    ring(p,c,x+.119,y+.134,z,.072)
  }
  function books(p:Group,x:number,y:number,z:number,c:string){
    for(let i=0;i<3;i++){
      const b=group(p,x,y+.115*i,z,i*.125-.12)
      box(b,[ink,c,oak][i],0,.055,0,.57,.11,.416,.06)
      box(b,cream,0,.055,.012,.537,.073,.41)
    }
  }
  function chair(p:Group,x:number,z:number,yaw:number,c=violet,meetingSeat=false){
    const a=group(p,x,0,z,yaw)
    pool(a,0,0,1.54,1.45,'#231829a6',.053)
    for(let i=0;i<5;i++){
      const leg=group(a,0,0,0,i*Math.PI*.4)
      box(leg,ink,0,.143,.242,.07,.07,.483)
      ball(leg,ink,0,.095,.476,.126)
    }
    drum(a,ink,0,.36,0,.069,.47)
    box(a,c,0,.615,0,.92,.22,.893,.184)
    box(a,c,0,1.001,meetingSeat?-.47:-.396,.944,meetingSeat?.71:.966,.225,.189).rotation.x=-.157
    if(meetingSeat)return
    for(const i of [-1,1]){
      box(a,ink,i*.463,.762,0,.049,.357,.067)
      box(a,c,i*.463,.935,0,.111,.092,.45,.21)
    }
  }
  function station(p:Group,m:Member){
    const side=Math.sign(m.x)
    const a=group(p,side*6.706,0,m.z-.86,-side*.664)
    const c=m.color
    pool(a,0,0,5.4,4)
    box(a,'#887fa4',0,.016,.3,4.14,.03,3.17,.08)
    pool(a,0,.34,4,2.62,'#251337aa',.033)
    for(const i of [-1,1]){
      box(a,cream,i*1.428,.557,0,.691,1.07,1.26,.051)
      for(const y of [.37,.71,1]){
        box(a,oak,i*1.428,y-.185,.64,.23,.038,.047)
        box(a,'#bfa297',i*1.428,y,.636,.635,.017,.01)
      }
    }
    box(a,glow(c),0,1.1,0,3.82,.058,1.524,.05)
    box(a,oak,0,1.203,0,3.929,.158,1.603,.06)
    box(a,ink,0,1.312,.473,1.039,.05,.324,.087)
    for(let i=0;i<12;i++)box(a,'#958fac',i*.08-.444,1.34,.47,.058,.012,.232)
    ball(a,cream,.769,1.318,.431,.164,.105,.244)
    const display=s.art('screen'+m.id,400,240,t=>{
      t.fillStyle='#211e43';t.fillRect(0,0,400,240)
      t.fillStyle=c;t.fillRect(18,18,111,7)
      t.save();t.translate(33,67);t.scale(1.06,1.06)
      t.shadowBlur=16;t.shadowColor=c;symbol(t,m.id);t.restore()
      for(let j=0;j<5;j++){
        t.fillStyle=j%2?c:'#746ca7'
        if(m.id==='data')t.fillRect(183+j*39,194,23,-[66,102,80,114,146][j])
        else t.fillRect(176+(j%2)*19,59+j*31,174-j%3*29,10)
      }
    })
    const dual=m.id==='data'
    for(const offset of dual?[-.683,.683]:[0]){
      const mon=group(a,offset,1.29,-.26,-offset*.24)
      box(mon,ink,0,.033,0,.68,.062,.394)
      box(mon,ink,0,.365,0,.128,.66,.073)
      const w=dual?1.34:1.93
      box(mon,ink,0,.884,0,w,1.104,.129,.063)
      panel(mon,display,0,.884,.068,w-.113,.991)
    }
    books(a,-side*1.461,1.291,.329,c)
    mug(a,side*1.28,1.288,.37)
    const lx=side*1.649
    drum(a,ink,lx,1.32,-.3,.195,.072)
    drum(a,ink,lx,1.87,-.3,.023,1.09)
    drum(a,ink,lx,2.43,-.3,.186,.225,1.4)
    drum(a,glow('#fff1ba'),lx,2.307,-.3,.248,.043)
    s.halo(a,lx,2.27,-.162,1.16,.96,'#ffba66b6')
    pool(a,lx,-.28,1.49,1.1,'#ffe296bb',1.29)
    chair(a,0,1.31,Math.PI+side*.43,'#81799f')
    // Tinted dividers with metal frames and an accessory shelf.
    const glass=s.art('glass',4,4,t=>{t.fillStyle='#9285e233';t.fillRect(0,0,4,4)})
    panel(a,glass,0,1.564,-.99,4,3.12)
    for(const i of [-2,2])box(a,ink,i,1.574,-.99,.052,3.14,.052)
    box(a,ink,0,3.142,-.99,4.05,.06,.06)
    box(a,oak,0,2.709,-.79,3.61,.093,.425)
    box(a,glow(c),0,2.657,-.595,3.56,.038,.028)
    plant(a,-side*1.336,2.76,-.767,.437)
    if(dual)panel(a,display,.78,3.145,-.72,1.257,.731)
    else for(let j=0;j<6;j++){
      const h=.386+(j%3)*.069
      box(a,[ink,c,cream][j%3],side*(.419+j*.153),2.761+h/2,-.78,.139,h,.315)
    }
  }
  function meeting(){
    const a=new Group()
    a.position.z=tableZ
    drum(a,'#877da6',0,.019,0,3.388,.036)
    drum(a,'#9587ac',0,.042,0,3.308,.012)
    const weave=s.art('weave',512,512,t=>{
      t.beginPath();t.arc(256,256,256,0,Math.PI*2);t.clip()
      for(let i=0;i<512;i+=2){
        t.fillStyle=i%4?'#f7dafa23':'#31235020'
        t.fillRect(0,i,512,1);t.fillRect(i,0,1,512)
      }
    })
    panel(a,weave,0,.049,0,6.616,6.616).rotation.x=-Math.PI/2
    pool(a,0,0,6,5.5,'#271742ef',.052)
    pool(a,0,0,5.54,5.54,'#c77affea',.065).material.blending=AdditiveBlending
    drum(a,glow('#ce9aff'),0,.111,0,1.57,.095)
    drum(a,'#665481',0,.562,0,1.531,.847,.975)
    drum(a,glow('#ffe5ae'),0,.941,0,2.092,.095)
    drum(a,oak,0,1.033,0,2.105,.125)
    drum(a,'#f0dcca',0,1.104,0,2.075,.033)
    chair(a,0,2.552,Math.PI,'#605781')
    for(const member of team.slice(1)){
      const place=seat(member)
      chair(a,place.x,place.z-tableZ,place.yaw,'#605781',true)
    }
    s.halo(a,0,.944,2.086,3.3,.218,'#ffa250cc')
    books(a,.75,1.128,.975,violet)
    mug(a,-.657,1.125,.843)
    const laptop=group(a,-1.302,1.13,.389,.354)
    box(laptop,ink,0,.034,0,.802,.067,.51)
    box(laptop,violet,0,.291,.29,.802,.535,.051,.065).rotation.x=.142
    panel(laptop,s.art('badgeconsultant',100,100,t=>symbol(t,'consultant')),0,.283,.33,.274,.274).rotation.x=.142
    const board=s.art('diagram',360,220,t=>{
      t.shadowColor=mint;t.shadowBlur=15
      t.beginPath();t.roundRect(10,10,340,199,26)
      t.fillStyle='#39368199';t.fill();t.lineWidth=5;t.strokeStyle=mint;t.stroke()
      t.stroke(new Path2D('M46 70H92V157M92 90H126M92 157H126'))
      for(const [x,y] of [[49,70],[136,90],[136,157]]){
        t.beginPath();t.arc(x,y,12,0,Math.PI*2);t.fillStyle=mint;t.fill()
      }
      for(const y of [67,137]){
        t.fillRect(174,y,124,7);t.fillRect(174,y+21,87,5)
      }
    })
    const screen=panel(a,board,.893,1.808,-.081,1.705,1.117)
    screen.rotation.set(-.264,-.173,0)
    pool(a,.88,-.065,2.3,.806,'#66ffffdd',1.131)
    return a
  }
  return {station,meeting,plant,mug}
}
