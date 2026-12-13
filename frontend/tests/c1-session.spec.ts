import {expect,test} from '@playwright/test'
import {execFileSync} from 'node:child_process'
import {randomUUID} from 'node:crypto'

// Offline speech fixtures. No simulated approval and no provider credentials.
function wav(text:string){
 return execFileSync('ffmpeg',['-loglevel','error','-f','lavfi','-i','flite=text='+text+':voice=slt',
  '-af','silenceremove=stop_periods=1:stop_duration=0.25:stop_threshold=-55dB','-ar','16000','-f','wav','-'])
}
test('five hands-free turns refresh the target and never listen during replies',async({page,baseURL})=>{
 const phrases=['Sell tomato 37 kg','24 rupees per kg','ready today','buyer pickup','my locality']
 const clips=phrases.map(s=>wav(s).toString('base64'))
 const reply=wav('Draft saved')
 const signup=await page.request.post('/api/v1/auth/register',{headers:{Origin:new URL(baseURL!).origin},data:{
  role:'SELLER',username:'loop_'+randomUUID().replaceAll('-',''),password:randomUUID(),display_name:'Session fixture',
  language:'en',declared_locality:{pin:'999999',office_name:'Loop ward',district:'Example',state:'Synthetic',confirmed:true}}})
 expect(signup.status()).toBe(200)
 await page.route('**/api/v1/capabilities',r=>r.fulfill({json:{recognition_locales:['en'],speech_locales:['en'],history_retention_days:30}}))
 const ids=new Set<string>()
 let taskRef:unknown=null
 await page.route('**/wishu/turn',async r=>{
  const req=r.request()
  const form=await new Response(req.postDataBuffer(),{headers:{'content-type':req.headers()['content-type']}}).formData()
  const i=ids.size,id=String(form.get('client_turn_id'))
  expect(i).toBeLessThan(5)
  expect(ids.has(id)).toBe(false)
  expect((form.get('audio') as Blob).size).toBeGreaterThan(1000)
  expect(form.get('expected_generation')).toBe(String(i))
  expect(JSON.parse(String(form.get('task_ref')))).toEqual(taskRef)
  ids.add(id)
  // Substitute transcription only. Real server executes and persists each text turn.
  const res=await page.request.post(req.url(),{headers:{Origin:new URL(baseURL!).origin,'X-CSRF-Token':req.headers()['x-csrf-token'],'Idempotency-Key':id},data:{
   modality:'TEXT',text:phrases[i],client_turn_id:id,expected_generation:i,task_ref:taskRef}})
  expect(res.status()).toBe(200)
  const turn=await res.json()
  expect(turn.outcome).toBe('DRAFT')
  taskRef=turn.task_ref
  await r.fulfill({json:{...turn,transcript:phrases[i],speech_status:'AVAILABLE'}})
 })
 await page.route('**/wishu/turns/*/speech',r=>r.fulfill({body:reply,contentType:'audio/wav'}))
 await page.addInitScript(clips=>{
  const stats={starts:0,overlap:false,latency:[] as number[],lastSpeech:0,tracks:[] as MediaStreamTrack[]}
  Reflect.set(window,'stats',stats)
  let ctx:AudioContext
  let output:HTMLMediaElement|undefined
  const monitor=(source:AudioNode,input:boolean)=>{
   const meter=ctx.createAnalyser(),buffer=new Float32Array(256)
   meter.fftSize=256
   source.connect(meter)
   const tick=()=>{
    meter.getFloatTimeDomainData(buffer)
    if(buffer.some(v=>Math.abs(v)>0.01)){
     if(input)stats.lastSpeech=performance.now()
     else if(stats.latency.length<stats.starts)stats.latency.push(Math.round(performance.now()-stats.lastSpeech))
    }
    if(!input||stats.tracks.at(-1)?.readyState==='live')requestAnimationFrame(tick)
   }
   tick()
  }
  const play=HTMLMediaElement.prototype.play
  HTMLMediaElement.prototype.play=function(){
   ctx??=new AudioContext()
   if(!output){
    output=this
    const source=ctx.createMediaElementSource(this)
    source.connect(ctx.destination)
    monitor(source,false)
   }
   if(!this.muted&&stats.tracks.some(t=>t.readyState==='live'))stats.overlap=true
   return play.call(this)
  }
  Object.defineProperty(navigator.mediaDevices,'getUserMedia',{value:async()=>{
   if(output&&!output.muted&&!output.paused&&!output.ended)stats.overlap=true
   const stream=ctx.createMediaStreamDestination()
   stats.tracks.push(...stream.stream.getTracks())
   const clip=clips[stats.starts++]
   if(clip){
    const source=ctx.createBufferSource()
    source.buffer=await ctx.decodeAudioData(Uint8Array.from(atob(clip),c=>c.charCodeAt(0)).buffer)
    source.connect(stream);monitor(source,true);source.start(ctx.currentTime+0.2)
   }
   return stream.stream
  }})
 },clips)
 await page.goto('/')
 await page.getByTestId('wishu-session-start').click()
 await page.waitForFunction(()=>Reflect.get(window,'stats').starts===6,undefined,{timeout:34000})
 await page.getByTestId('wishu-session-stop').click()
 const data=await page.evaluate(()=>{
  const s=Reflect.get(window,'stats')
  return {latency:s.latency,overlap:s.overlap,ended:s.tracks.every((t:MediaStreamTrack)=>t.readyState==='ended')}
 })
 console.log('Browser audio onset ms',data)
 expect(data.ended).toBe(true)
 expect(data.overlap).toBe(false)
 expect(data.latency).toHaveLength(5)
 expect(ids.size).toBe(5)
})


test('leaving the tab during permission cancels hands-free capture',async({page,baseURL})=>{
 const signup=await page.request.post('/api/v1/auth/register',{headers:{Origin:new URL(baseURL!).origin},data:{
  role:'BUYER',username:'cancel_'+randomUUID().replaceAll('-',''),password:randomUUID(),display_name:'Cancel fixture',
  language:'en',declared_locality:{pin:'999999',office_name:'Loop ward',district:'Example',state:'Synthetic',confirmed:true}}})
 expect(signup.status()).toBe(200)
 await page.route('**/api/v1/capabilities',r=>r.fulfill({json:{recognition_locales:['en'],speech_locales:['en'],history_retention_days:30}}))
 let uploads=0
 page.on('request',r=>{if(r.url().endsWith('/wishu/turn'))uploads++})
 await page.addInitScript(()=>{
  Object.defineProperty(navigator.mediaDevices,'getUserMedia',{value:()=>new Promise(resolve=>{
   const track={stop:()=>Reflect.set(window,'released',true)}
   Reflect.set(window,'grant',()=>resolve({getTracks:()=>[track]}))
  })})
 })
 await page.goto('/')
 await page.getByTestId('wishu-session-start').click()
 await page.waitForFunction(()=>!!Reflect.get(window,'grant'))
 await page.evaluate(()=>{
  Object.defineProperty(document,'hidden',{value:true,configurable:true})
  document.dispatchEvent(new Event('visibilitychange'))
  Reflect.get(window,'grant')()
 })
 await page.waitForFunction(()=>Reflect.get(window,'released'))
 await expect(page.getByTestId('wishu-session-stop')).toHaveCount(0)
 expect(uploads).toBe(0)
})
