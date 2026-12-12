import {useEffect,useState,type FormEvent} from 'react'
import {request,useAction,useQuery,type Page} from '../api'
import {date,Dialog,ErrorBox,kg,Loading,money} from '../components/ui'
import {useT} from '../i18n'

type Category='ALL'|'CONVERSATION'|'OFFER'|'DECISION'|'AGREEMENT'
type Details = {
 status:string
 original_text?:string|null
 provider_transcript?:string|null
 corrected_text?:string|null
 response_text?:string|null
 event_type?:string
 commodity?:string
 qty_kg?:number
 total_paise?:number
 evidence_id?:string
}
type Entry={id:string;created_at:string;category:Exclude<Category,'ALL'>;details:Details}

export function DialogueHistory(){
 const t=useT(),task=useAction()
 const [search,setSearch]=useState(''),[query,setQuery]=useState(''),[cursor,setCursor]=useState('')
 const [category,setCategory]=useState<Category>('ALL'),[audio,setAudio]=useState<string>()
 const [selected,setSelected]=useState<Entry>()
 const params=new URLSearchParams({q:query,category})
 if(cursor)params.set('cursor',cursor)
 const history=useQuery<Page<Entry>>('/history/timeline?'+params)
 useEffect(()=>()=>{if(audio)URL.revokeObjectURL(audio)},[audio])
 function find(event:FormEvent){
  event.preventDefault()
  setCursor('');setQuery(search.trim())
 }
 function clear(){
  if(!selected)return
  void task.run(async()=>{
   await request('/wishu/history/'+selected.id,undefined,{method:'DELETE'})
   setSelected(undefined);setCursor('');history.refresh()
  })
 }
 const title=t('My History','मेरा इतिहास','నా చరిత్ర')
 return <section className="stack" aria-label={title}>
  <h2>{title}</h2>
  <form onSubmit={find} className="row">
   <label>{t('Search history','इतिहास खोजें','చరిత్రను వెతకండి')}
   <input value={search} maxLength={200} onChange={event=>setSearch(event.target.value)}/></label>
   <button>{t('Search','खोजें','వెతకండి')}</button>
  </form>
  <div aria-label={t('History filters','इतिहास फ़िल्टर','చరిత్ర వడపోతలు')} className="segments">
   {([
    ['ALL',t('All','सभी','అన్నీ')],['CONVERSATION',t('Conversations','बातचीत','సంభాషణలు')],
    ['OFFER',t('Offers','प्रस्ताव','ఆఫర్లు')],['DECISION',t('Decisions','निर्णय','నిర్ణయాలు')],
    ['AGREEMENT',t('Agreements','समझौते','ఒప్పందాలు')],
   ] as const).map(([id,label])=><button key={id} aria-pressed={category===id} onClick={()=>{setCategory(id);setCursor('')}}>{label}</button>)}
  </div>
  <ErrorBox error={history.error} retry={history.refresh}/>
  {history.loading&&<Loading/>}
  {history.data?.items.length===0&&<p>{category==='CONVERSATION'?t('No conversations found.','कोई बातचीत नहीं मिली।','సంభాషణలు దొరకలేదు.'):t('No records found.','कोई रिकॉर्ड नहीं मिला।','రికార్డులు దొరకలేదు.')}</p>}
  {history.data?.items.map(entry=>{
   const r=entry.details
   return <article className="card" key={entry.id}>
    <div className="spread"><span>{date(entry.created_at)}</span><small>{r.status.replaceAll('_',' ')}</small></div>
    {r.original_text&&<p>{r.original_text}</p>}
    {r.provider_transcript&&<p>{t('Recognized','पहचाना गया','గుర్తించిన వచనం')} · {r.provider_transcript}</p>}
    {r.corrected_text&&<p>{t('Corrected','सुधारा गया','సవరించిన వచనం')} · {r.corrected_text}</p>}
    {r.response_text&&<p>{r.response_text}</p>}
    {r.commodity&&<p>{r.commodity} · {kg(r.qty_kg)} · {money(r.total_paise)}</p>}
    {entry.category==='CONVERSATION'&&<button onClick={()=>{task.clear();setSelected(entry)}}>{t('Clear conversation entry','बातचीत हटाएँ','సంభాషణను తొలగించండి')}</button>}
    {r.evidence_id&&<button disabled={task.busy} onClick={()=>void task.run(async()=>setAudio(URL.createObjectURL(await request<Blob>('/voice/evidence/'+r.evidence_id,undefined,{blob:true}))))}>{t('Open decision recording','निर्णय की रिकॉर्डिंग खोलें','నిర్ణయ రికార్డింగ్ తెరవండి')}</button>}
   </article>
  })}
  <div className="row">
   {cursor&&<button onClick={()=>setCursor('')}>{t('Latest','नवीनतम','తాజావి')}</button>}
   {history.data?.next_cursor&&<button onClick={()=>setCursor(history.data!.next_cursor!)}>{t('Next','आगे','తదుపరి')}</button>}
  </div>
  {selected&&<Dialog title={t('Clear this entry?','यह बातचीत हटाएँ?','ఈ సంభాషణను తొలగించాలా?')} close={()=>setSelected(undefined)} locked={task.busy}>
   <p>{t('The conversation text will be removed. Agreements and their records stay in your account.','बातचीत हट जाएगी। समझौते और उनके रिकॉर्ड सुरक्षित रहेंगे।','సంభాషణ తొలగించబడుతుంది. ఒప్పందాలు, వాటి రికార్డులు ఖాతాలో ఉంటాయి.')}</p>
   <ErrorBox error={task.error}/>
   <button className="danger" onClick={clear} disabled={task.busy}>{t('Clear entry','हटाएँ','తొలగించండి')}</button>
  </Dialog>}
  {audio&&<Dialog title={t('Decision recording','निर्णय की रिकॉर्डिंग','నిర్ణయ రికార్డింగ్')} close={()=>setAudio(undefined)}>
   <audio aria-label={t('Decision recording','निर्णय की रिकॉर्डिंग','నిర్ణయ రికార్డింగ్')} src={audio} controls/>
  </Dialog>}
 </section>
}
