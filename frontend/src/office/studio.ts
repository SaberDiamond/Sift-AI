import * as T from 'three'
import {RoundedBoxGeometry} from 'three/addons/geometries/RoundedBoxGeometry.js'

export const cream='#fff4e6', oak='#e8af77', ink='#292445', violet='#635696', mint='#69ffff'
export type Paint=string|T.Material
export function group(parent:T.Object3D,x=0,y=0,z=0,yaw=0){
  const g=new T.Group()
  g.position.set(x,y,z)
  g.rotation.y=yaw
  parent.add(g)
  return g
}

// Scene-local resources, shared across furniture and characters.
export class Studio {
  shapes=new Map<string,T.BufferGeometry>()
  colors=new Map<string,T.Material>()
  private maps:T.Texture[]=[]
  private batches:T.InstancedMesh[]=[]
  shape(key:string,make:()=>T.BufferGeometry){
    if(!this.shapes.has(key))this.shapes.set(key,make())
    return this.shapes.get(key)!
  }
  material(color:string,glow=false){
    const key=color+glow
    if(!this.colors.has(key))this.colors.set(key,glow?
      new T.MeshBasicMaterial({color}):new T.MeshStandardMaterial({color,roughness:.54}))
    return this.colors.get(key)!
  }
  glow=(c:string)=>this.material(c,true)
  mesh(parent:T.Object3D,geo:T.BufferGeometry,paint:Paint,x:number,y:number,z:number,w=1,h=1,d=1){
    const m=new T.Mesh(geo,typeof paint==='string'?this.material(paint):paint)
    m.position.set(x,y,z)
    m.scale.set(w,h,d)
    parent.add(m)
    return m
  }
  box=(p:T.Object3D,c:Paint,x:number,y:number,z:number,w:number,h:number,d:number,r=0)=>{
    const geo=this.shape('box'+r,()=>r?new RoundedBoxGeometry(1,1,1,r>.2?3:1,r):new T.BoxGeometry())
    return this.mesh(p,geo,c,x,y,z,w,h,d)
  }
  ball=(p:T.Object3D,c:Paint,x:number,y:number,z:number,w:number,h=w,d=w)=>
    this.mesh(p,this.shape('ball',()=>new T.SphereGeometry(.5,16,12)),c,x,y,z,w,h,d)
  drum=(p:T.Object3D,c:Paint,x:number,y:number,z:number,r:number,h:number,base=1)=>
    this.mesh(p,this.shape('drum'+base,()=>new T.CylinderGeometry(1,base,1,32)),c,x,y,z,r,h,r)
  ring=(p:T.Object3D,c:Paint,x:number,y:number,z:number,r:number)=>
    this.mesh(p,this.shape('ring',()=>new T.TorusGeometry(1,.075,8,40)),c,x,y,z,r,r,r)
  art(key:string,w:number,h:number,paint:(ctx:CanvasRenderingContext2D)=>void){
    if(!this.colors.has(key)){
      const canvas=document.createElement('canvas')
      canvas.width=w;canvas.height=h
      paint(canvas.getContext('2d')!)
      const map=new T.CanvasTexture(canvas)
      map.colorSpace=T.SRGBColorSpace
      map.anisotropy=4
      this.maps.push(map)
      this.colors.set(key,new T.MeshBasicMaterial({map,transparent:true,depthWrite:false,side:T.DoubleSide}))
    }
    return this.colors.get(key)!
  }
  panel=(p:T.Object3D,c:Paint,x:number,y:number,z:number,w:number,h:number)=>
    this.mesh(p,this.shape('plane',()=>new T.PlaneGeometry()),c,x,y,z,w,h)
  pool=(p:T.Object3D,x:number,z:number,w:number,d:number,color='#21133288',y=.014)=>{
    const a=this.art('pool'+color,128,128,ctx=>{
      const gradient=ctx.createRadialGradient(64,64,0,64,64,64)
      gradient.addColorStop(0,color);gradient.addColorStop(1,color.slice(0,7)+'00')
      ctx.fillStyle=gradient;ctx.fillRect(0,0,128,128)
    })
    const m=this.panel(p,a,x,y,z,w,d)
    m.rotation.x=-Math.PI/2
    return m
  }
  // Camera-facing, soft light spill without a second render pass.
  halo=(p:T.Object3D,x:number,y:number,z:number,w:number,h:number,color:string)=>{
    const m=this.pool(p,x,z,w,h,color,y)
    m.rotation.x=-.54
    m.material.blending=T.AdditiveBlending
    m.renderOrder=2
  }
  // Batch only rigid parts in local coordinates. Moving joints remain independent.
  batch(root:T.Group){
    root.updateWorldMatrix(true,true)
    const inverse=root.matrixWorld.clone().invert()
    const sets=new Map<string,T.Mesh[]>()
    root.traverse(m=>{
      if(!(m instanceof T.Mesh)||m.material.transparent||m instanceof T.InstancedMesh)return
      const key=m.geometry.uuid+m.material.uuid
      if(!sets.has(key))sets.set(key,[])
      sets.get(key)!.push(m)
    })
    for(const meshes of sets.values()){
      if(meshes.length<2)continue
      const {geometry,material}=meshes[0]
      const batch=new T.InstancedMesh(geometry,material,meshes.length)
      meshes.forEach((m,i)=>{
        batch.setMatrixAt(i,new T.Matrix4().multiplyMatrices(inverse,m.matrixWorld))
        m.removeFromParent()
      })
      root.add(batch)
      this.batches.push(batch)
    }
  }
  dispose(){
    for(const collection of [this.shapes.values(),this.colors.values(),this.maps,this.batches])
      for(const item of collection)item.dispose()
  }
}
