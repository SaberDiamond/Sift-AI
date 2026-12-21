import {ChartColumn,FileText,MessagesSquare,Search,Sparkles} from 'lucide-react'
export const team=[
  {id:'consultant',color:'#8671ff',ink:'#5946b9',icon:Sparkles,x:-.49,z:-1.54},
  {id:'research',color:'#c08aff',ink:'#8845be',icon:Search,x:-4.15,z:-1.54},
  {id:'data',color:'#24e1e3',ink:'#087b83',icon:ChartColumn,x:4.15,z:-1.54},
  {id:'document',color:'#ffb32c',ink:'#a55b04',icon:FileText,x:-4.28,z:4.08},
  {id:'customer_insights',color:'#ff7487',ink:'#c03459',icon:MessagesSquare,x:4.28,z:4.08},
] as const
export type Member=typeof team[number]
export type Role=Member['id']
