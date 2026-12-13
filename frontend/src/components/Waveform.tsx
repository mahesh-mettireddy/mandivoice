import {useEffect,useRef,type RefObject} from 'react'

/* Draws the recorder's genuine input level (Web Audio analyser, see audio.ts) as a rolling bar history.
   Nothing is synthesised: when the level is 0 the bars are flat. Decorative for assistive tech; the
   adjacent <meter> carries the accessible value. */
export function Waveform({level,zone}:{level:RefObject<number>;zone?:RefObject<HTMLElement|null>}){
 const canvas=useRef<HTMLCanvasElement>(null)
 useEffect(()=>{
  const node=canvas.current
  if(!node)return
  const ctx=node.getContext('2d')
  if(!ctx)return
  const bars=40,history=new Array<number>(bars).fill(0)
  const ratio=Math.min(2,window.devicePixelRatio||1)
  const width=node.clientWidth,height=node.clientHeight
  node.width=width*ratio;node.height=height*ratio;ctx.scale(ratio,ratio)
  const colour=getComputedStyle(node).color
  let frame=0,tick=0
  function draw(){
   const value=Math.max(0,Math.min(1,level.current??0))
   zone?.current?.style.setProperty('--level',value.toFixed(3))
   if(++tick%3===0){history.shift();history.push(value)}
   ctx!.clearRect(0,0,width,height)
   ctx!.fillStyle=colour
   const gap=3,w=(width-gap*(bars-1))/bars
   history.forEach((v,i)=>{
    const h=Math.max(3,v*height)
    ctx!.globalAlpha=.35+.65*(i/bars)
    ctx!.beginPath();ctx!.roundRect(i*(w+gap),(height-h)/2,w,h,w/2);ctx!.fill()
   })
   frame=requestAnimationFrame(draw)
  }
  frame=requestAnimationFrame(draw)
  return ()=>{cancelAnimationFrame(frame);zone?.current?.style.setProperty('--level','0')}
 },[level,zone])
 return <canvas ref={canvas} className="wave" aria-hidden="true" data-testid="voice-waveform"/>
}
