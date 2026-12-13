import {expect,test} from '@playwright/test'
import {execFileSync} from 'node:child_process'
import {randomUUID} from 'node:crypto'

// Offline speech fixtures. No simulated approval and no provider credentials.
function wav(text:string){
 return execFileSync('ffmpeg',['-loglevel','error','-f','lavfi','-i','flite=text='+text.replaceAll(',', ' ')+':voice=slt',
  '-af','silenceremove=stop_periods=1:stop_duration=0.25:stop_threshold=-55dB','-ar','16000','-f','wav','-'])
}
for(const demo of [true,false])test(demo?'farmer waits twelve seconds, corrects price and stops at publication review':'five hands-free turns refresh the target and never listen during replies',async({page,baseURL})=>{
 test.setTimeout(90000)
 const phrases=demo?['Hi Wishu, I have 500 kilograms of tomatoes to sell.', '24 rupees per kilogram.',
  'Actually, make that 25 rupees.', 'Ready today until 2026-12-20', 'My location, buyer collects, partial purchase', 'publish']:['Sell tomato 37 kg','24 rupees per kg','ready today','buyer pickup','my locality']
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
  expect(i).toBeLessThan(phrases.length)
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
  if(demo&&i===5){
   expect(turn.outcome).toBe('APPROVAL_REQUIRED')
   expect(turn.cards[0].data.canonical_display).toMatchObject({qty_kg:500,ask_rate_paise_per_kg:2500,gross_paise:1250000})
  }else{
   expect(turn.outcome).toBe('DRAFT')
   if(demo&&i===0)expect(turn.text).toContain('What price')
   if(demo&&i===1)expect(turn.cards[0].data.fields.ask_rate_paise_per_kg).toBe(2400)
   if(demo&&i>=2)expect(turn.cards[0].data.fields.ask_rate_paise_per_kg).toBe(2500)
   if(taskRef)expect(turn.task_ref.id).toBe((taskRef as {id:string}).id)
   taskRef=turn.task_ref
  }
  await r.fulfill({json:{...turn,transcript:phrases[i],speech_status:'AVAILABLE'}})
 })
 await page.route('**/wishu/turns/*/speech',r=>r.fulfill({body:reply,contentType:'audio/wav'}))
 await page.addInitScript(({clips,demo})=>{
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
    source.connect(stream);monitor(source,true);source.start(ctx.currentTime+(demo&&stats.starts===2?12.5:0.2))
   }
   return stream.stream
  }})
 },{clips,demo})
 await page.goto('/')
 await page.getByTestId('wishu-session-start').click()
 if(demo){
  await expect.poll(()=>ids.size,{timeout:75000}).toBe(6)
  await expect(page.getByTestId('wishu-session-stop')).toHaveCount(0)
  await page.waitForTimeout(800)
  expect(await page.evaluate(()=>Reflect.get(window,'stats').starts)).toBe(6)
  const tasks=await (await page.request.get('/api/v1/wishu/tasks')).json()
  expect(tasks.items).toHaveLength(1)
  expect(tasks.active_card.data.state).toBe('DRAFT')
 }else{
  await page.waitForFunction(()=>Reflect.get(window,'stats').starts===6,undefined,{timeout:44000})
  await page.getByTestId('wishu-session-stop').click()
 }
 const data=await page.evaluate(()=>{
  const s=Reflect.get(window,'stats')
  return {latency:s.latency,overlap:s.overlap,ended:s.tracks.every((t:MediaStreamTrack)=>t.readyState==='ended')}
 })
 console.log('Browser audio onset ms',data)
 expect(data.ended).toBe(true)
 expect(data.overlap).toBe(false)
 expect(data.latency).toHaveLength(phrases.length)
 expect(ids.size).toBe(phrases.length)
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

test('silence and a short noise burst time out without an upload',async({page,baseURL})=>{
 const signup=await page.request.post('/api/v1/auth/register',{headers:{Origin:new URL(baseURL!).origin},data:{
  role:'SELLER',username:'quiet_'+randomUUID().replaceAll('-',''),password:randomUUID(),display_name:'Quiet fixture',
  language:'en',declared_locality:{pin:'999999',office_name:'Loop ward',district:'Example',state:'Synthetic',confirmed:true}}})
 expect(signup.status()).toBe(200)
 await page.route('**/api/v1/capabilities',r=>r.fulfill({json:{recognition_locales:['en'],speech_locales:['en'],history_retention_days:30}}))
 let uploads=0
 page.on('request',r=>{if(r.url().endsWith('/wishu/turn'))uploads++})
 await page.addInitScript(()=>{
  Object.defineProperty(navigator.mediaDevices,'getUserMedia',{value:async()=>{
   const ctx=new AudioContext(),stream=ctx.createMediaStreamDestination()
   const noise=ctx.createOscillator(),gain=ctx.createGain()
   gain.gain.value=.05
   noise.connect(gain).connect(stream)
   noise.start(ctx.currentTime+.5)
   noise.stop(ctx.currentTime+.52)
   Reflect.set(window,'track',stream.stream.getTracks()[0])
   return stream.stream
  }})
 })
 await page.goto('/')
 await page.getByTestId('wishu-session-start').click()
 await page.waitForFunction(()=>Reflect.get(window,'track')?.readyState==='live')
 await expect(page.getByTestId('wishu-session-stop')).toHaveCount(0,{timeout:24000})
 expect(await page.evaluate(()=>Reflect.get(window,'track').readyState)).toBe('ended')
 expect(uploads).toBe(0)
})
