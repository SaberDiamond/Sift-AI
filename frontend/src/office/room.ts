import {Group} from 'three'
import {Studio,group,cream,ink,oak} from './studio.ts'
import {symbol} from './robots.ts'
import {furnishings} from './furniture.ts'
import {team} from './team.ts'

export function makeRoom(s:Studio){
  const room=new Group()
  const {box,panel,pool,drum,glow}=s
  const {plant,station,mug}=furnishings(s)
  const sky=s.art('sunset',1536,384,c=>{
    const g=c.createLinearGradient(0,0,0,384)
    ;['#7565bf','#ec9eb1','#ffc486','#877fbb'].forEach((v,i)=>g.addColorStop(i/3,v))
    c.fillStyle=g;c.fillRect(0,0,1536,384)
    for(let j=0;j<3;j++)for(let i=0;i<55;i++){
      const x=i*30+j*11,y=100+j*62+Math.sin(i*187+j)*72
      c.fillStyle=['#967aac77','#695e91aa','#494373dd'][j]
      c.fillRect(x,y,37,384)
      for(let k=0;k<28;k++)if((k+i)%3){
        c.fillStyle=k%2?'#fff2b392':'#feeaff55'
        c.fillRect(x+4+k%3*9,y+8+Math.floor(k/3)*14,5,6)
      }
    }
  })
  panel(room,sky,0,2.9,-6.85,22,6)
  for(let i=-5;i<=5;i++)box(room,ink,i*1.84,2.6,-6.69,.088,5.34,.142)
  for(const y of [.215,1.043,3.541,4.719])box(room,ink,0,y,-6.64,22,.091,.121)
  box(room,ink,0,.125,-6.6,22,.269,.343)
  const floor=s.art('parquet',1536,1024,c=>{
    for(let j=0;j<17;j++)for(let i=-1;i<9;i++){
      c.fillStyle=['#eacebe','#edd5c5','#f1d8c5','#e8cdbc'][(j*19+(i+1)*7)%4]
      c.fillRect(i*192+(j%3)*64,j*64,192,64)
      c.strokeStyle='#ab818550';c.lineWidth=1
      c.strokeRect(i*192+(j%3)*64,j*64,192,64)
    }
    const light=c.createLinearGradient(0,0,1231,542)
    light.addColorStop(0,'#9b80ff77');light.addColorStop(.38,'#ffe8b966')
    light.addColorStop(.69,'#be8bb44d');light.addColorStop(1,'#ffd48b55')
    c.fillStyle=light;c.fillRect(0,0,1536,1024)
    for(let i=0;i<14;i++){
      c.save();c.translate(i*142-160,0);c.transform(1,0,-.35,1,0,0)
      const ray=c.createLinearGradient(0,0,0,970)
      ray.addColorStop(0,'#fff3b975');ray.addColorStop(1,'#ffdba800')
      c.fillStyle=ray;c.fillRect(0,0,122,970);c.restore()
    }
  })
  floor.transparent=false;floor.depthWrite=true
  panel(room,floor,0,0,.795,22,15).rotation.x=-Math.PI/2
  box(room,ink,0,2.207,-6.53,7.512,4.42,.32)
  for(const i of [-1,1]){
    for(let j=0;j<15;j++)box(room,'#b47250',i*(1.78+j*.137),2.152,-6.327,.084,4.295,.159)
    box(room,glow('#ffe5af'),i*1.681,2.19,-6.305,.054,4.317,.109)
    pool(room,i*1.69,-5.866,2.927,3.4,'#ffc369c0')
  }
  panel(room,s.art('brand',720,260,c=>{
    c.shadowColor='#ac87ff';c.shadowBlur=27
    c.save();c.translate(35,24);c.scale(2,2);symbol(c,'consultant');c.restore()
    c.fillStyle='#fff8fa';c.font='bold 136px Arial';c.fillText('Sift AI',271,175)
  }),0,3.011,-6.337,3.21,1.213)
  // Soft upholstery and a warm coffee bar beneath the sign.
  const sofa=group(room,-1.034,0,-5.44)
  pool(sofa,0,.092,4.805,2.878)
  box(sofa,'#655483',0,.37,0,3.23,.502,1.267,.12)
  for(const i of [-1,1]){
    box(sofa,'#9681ac',i*.654,.648,.154,1.298,.304,1.017,.154)
    box(sofa,'#9987b7',i*.648,1.058,-.423,1.288,.924,.384,.154).rotation.x=-.155
    box(sofa,'#72628d',i*1.481,.733,0,.359,.837,1.252,.156)
    box(sofa,i>0?'#ffc47d':'#6ed6c7',i*.973,1.031,-.054,.511,.513,.248,.22).rotation.z=i*.326
  }
  const cafe=group(room,2.347,0,-5.739)
  pool(cafe,0,0,4,2.65)
  box(cafe,oak,0,.642,0,2.305,1.277,1.105,.064)
  for(let j=0;j<3;j++){
    box(cafe,'#bb7849',-.756+j*.76,.628,.562,.731,1.197,.045,.041)
    box(cafe,ink,-.756+j*.76,1.062,.586,.25,.05,.042)
  }
  box(cafe,cream,0,1.326,0,2.425,.117,1.175,.056)
  box(cafe,ink,-.274,1.858,0,.831,.92,.646,.09)
  box(cafe,glow('#8cfff6'),-.274,2.114,.337,.455,.075,.023)
  box(cafe,cream,-.274,1.439,.362,.718,.055,.376)
  mug(cafe,-.291,1.465,.435)
  box(cafe,oak,.249,2.756,-.191,1.919,.084,.58)
  for(let j=0;j<4;j++)mug(cafe,-.456+j*.419,2.803,-.156)
  plant(cafe,.673,1.392,0,.682)
  const table=group(room,-1.54,0,-3.957)
  pool(table,0,0,2.58,1.78)
  drum(table,ink,0,.327,0,.174,.638,2)
  drum(table,oak,0,.667,0,.759,.103)
  mug(table,.24,.719,.174)
  plant(table,-.303,.719,0,.327)
  for(const x of [-3.77,3.83,-6.64,6.64]){
    const light=group(room,x,0,Math.abs(x)<5?-5.23:-4.075)
    drum(light,ink,0,4.74,0,.019,2.2)
    drum(light,'#b86836',0,3.68,0,.194,.455,2.52)
    drum(light,glow('#fff8bf'),0,3.445,0,.485,.056)
    s.halo(light,0,3.42,.19,2.49,1.784,'#ffa44ea3')
    pool(light,0,0,4.34,3.627,'#ffb05fa8')
  }
  for(const side of [-1,1]){
    plant(room,side*4.24,0,-5.19,1.596)
    plant(room,side*7.784,0,.68,1.364)
    plant(room,side*7.281,0,5.84,1.61)
    pool(room,side*4.41,2.01,5.89,8.417,side>0?'#ffa58764':'#b991ff66')
  }
  for(const side of [-1,1]){
    s.halo(room,side*1.68,2.69,-6.12,.82,4.4,'#ff965989')
  }
  for(const member of team){
    if(member.id!=='consultant')station(room,member)
    pool(room,member.x,member.z,2.253,1.365,'#331648bc',.067)
    pool(room,member.x,member.z,1.322,.683,'#251343cf',.069)
  }
  s.batch(room)
  return room
}
