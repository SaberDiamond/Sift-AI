import {useLayoutEffect,useRef} from 'react'
import {team} from './team'
import {useFrame,useThree} from '@react-three/fiber'
import {approach,framing,clamp,dragged,height,pan,views,rotate,shot,zoom,type Shot} from './camera'

export interface Navigation {
  request:{name:Shot}
  manual:()=>void
  reduced:boolean
}
export function CameraRig({request,manual,reduced,positions}:Navigation & {positions:{x:number;z:number}[]}){
  const {gl,camera,size,invalidate}=useThree()
  const current=useRef(shot('overview',size.width))
  const goal=useRef({...current.current})
  useLayoutEffect(()=>{
    goal.current=shot(request.name,size.width)
    invalidate()
  },[request,size.width,invalidate])

  useFrame((_,delta)=>{
    const follow=positions[team.findIndex(m=>m.id===request.name)]
    if(follow){
      goal.current.x=follow.x
      goal.current.z=follow.z
    }
    const p=current.current
    if(approach(p,goal.current,delta,reduced))invalidate()
    // Always orbit outside the room. Offset in screen space to clear the inspector.
    const distance=20/Math.cos(.541)
    camera.rotation.set(-p.pitch,p.yaw,0,'YXZ')
    const {scale,x,z}=framing(p,size.width/size.height)
    camera.position.set(x,p.y,z)
    camera.zoom=size.height*scale/height
    camera.translateZ(distance)
    camera.translateX(p.shift*size.width/camera.zoom)
    camera.updateProjectionMatrix()
  },-1)

  useLayoutEffect(()=>{
    const canvas=gl.domElement
    const pointers=new Map<number,{x:number;y:number;startX:number;startY:number}>()
    let moved=false
    const change=()=>{manual();invalidate()}
    const focused=!(request.name in views)
    function adjust(factor:number){
      const p=goal.current
      zoom(p,factor)
      if(focused)p.zoom=clamp(p.zoom,2.14,request.name==='consultant'?2.65:3.6)
    }
    function wheel(e:WheelEvent){
      const p=goal.current
      const delta=e.deltaY*(e.deltaMode===1?16:e.deltaMode===2?size.height:1)
      if(!delta||(!e.ctrlKey && (delta>0?p.zoom<=1:p.zoom>=3.6)))return
      const old=p.zoom
      adjust(Math.exp(clamp(-delta*(e.ctrlKey?.01:.0019),-.45,.45)))
      if(old===p.zoom&&!e.ctrlKey)return
      e.preventDefault()
      if(!focused){
        const scale=height*(1/old-1/p.zoom)/size.height
        pan(p,-(e.offsetX-size.width/2)*scale,(e.offsetY-size.height/2)*scale)
        if(p.zoom<1.3){
          const k=(p.zoom-1)/.3
          p.x*=k;p.z*=k
          p.y+= (shot('overview',size.width).y-p.y)*(1-k)
        }
      }
      change()
    }
    function down(e:PointerEvent){
      if(e.button!==0)return
      if(!pointers.size)moved=false
      pointers.set(e.pointerId,{x:e.clientX,y:e.clientY,startX:e.clientX,startY:e.clientY})
      if(pointers.size>1)moved=true
      canvas.setPointerCapture(e.pointerId)
    }
    function move(e:PointerEvent){
      const point=pointers.get(e.pointerId)
      if(!point)return
      moved ||= dragged(Math.hypot(e.clientX-point.startX,e.clientY-point.startY),pointers.size)
      if(!moved)return
      const p=goal.current
      const dx=e.clientX-point.x,dy=e.clientY-point.y
      const other=[...pointers.values()].find(q=>q!==point)
      const scale=height/size.height/p.zoom
      if(other){
        const before=Math.hypot(point.x-other.x,point.y-other.y)
        const after=Math.hypot(e.clientX-other.x,e.clientY-other.y)
        if(before>5&&after>5)adjust(after/before)
        if(!focused)pan(p,dx*scale/2,-dy*scale/2)
      }else if(e.shiftKey && !focused)pan(p,dx*scale,-dy*scale)
      else rotate(p,dx,dy)
      point.x=e.clientX;point.y=e.clientY
      canvas.style.cursor='grabbing'
      change()
    }
    function up(e:PointerEvent){
      if(e.type==='pointercancel')moved=true
      pointers.delete(e.pointerId)
      if(!pointers.size)canvas.style.cursor=''
    }
    function block(e:MouseEvent){
      if(moved){e.preventDefault();e.stopImmediatePropagation()}
    }
    canvas.addEventListener('wheel',wheel,{passive:false})
    canvas.addEventListener('pointerdown',down)
    canvas.addEventListener('pointermove',move)
    canvas.addEventListener('pointerup',up)
    canvas.addEventListener('pointercancel',up)
    canvas.addEventListener('click',block,true)
    return ()=>{
      canvas.removeEventListener('wheel',wheel)
      canvas.removeEventListener('pointerdown',down)
      canvas.removeEventListener('pointermove',move)
      canvas.removeEventListener('pointerup',up)
      canvas.removeEventListener('pointercancel',up)
      canvas.removeEventListener('click',block,true)
    }
  },[gl,invalidate,manual,request,size])
  return null
}
