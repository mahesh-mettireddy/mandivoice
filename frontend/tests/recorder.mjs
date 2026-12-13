// Local synthetic stream. Use the browser's encoder without opening a microphone.
import { chromium } from 'playwright'
import { readFile } from 'node:fs/promises'

const source=await readFile(new URL('../src/audio.ts',import.meta.url),'utf8')
const types=JSON.parse(source.match(/const MIMES = (\[.*?\]);/)[1])
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH??'/usr/bin/chromium'})
try {
 const page=await browser.newPage()
 const result=await page.evaluate(async types=>{
  const supported=types.filter(type=>MediaRecorder.isTypeSupported(type))
  if(!supported.length)throw Error('Recorder encoding unavailable')
  const ctx=new AudioContext()
  const dest=ctx.createMediaStreamDestination()
  const tone=ctx.createOscillator()
  tone.connect(dest)
  tone.start()
  const recorder=new MediaRecorder(dest.stream,{mimeType:supported[0]})
  const data=await new Promise((resolve,reject)=>{
   recorder.onerror=()=>reject(Error('Recorder failed'))
   recorder.ondataavailable=e=>resolve(e.data)
   recorder.start()
   setTimeout(()=>recorder.stop(),600)
  })
  tone.stop()
  dest.stream.getTracks().forEach(t=>t.stop())
  await ctx.close()
  const bytes=new Uint8Array(await data.arrayBuffer())
  return {mime:recorder.mimeType,supported,base64:btoa(String.fromCharCode(...bytes))}
 },types)
 process.stdout.write(JSON.stringify(result))
} finally {
 await browser.close()
}
