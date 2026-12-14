import {useEffect,useState,type FormEvent} from 'react'
import {request,useAction,useQuery,type Page} from '../api'
import {date,Dialog,ErrorBox,kg,Loading,money,statusText} from '../components/ui'
import type {OpenReview} from './Goals'
import {actionLabel,Fields,type Data,type Review} from './Review'
import {visible,type Card,type TaskRef} from './WishuCard'
import {useT} from '../i18n'

type Category='ALL'|'CONVERSATION'|'OFFER'|'DECISION'|'AGREEMENT'
type Details = {
 status:string
 locale?:string
 error_code?:string
 proposal_action?:string
 snapshot?:{cards?:Card[];task_ref?:TaskRef;outcome?:string}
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

export function DialogueHistory({review,done,epoch,resumed}:{resumed:()=>void;review:OpenReview;done:(result:Data)=>void;epoch:number}){
 const t=useT(),task=useAction()
 const [search,setSearch]=useState(''),[query,setQuery]=useState(''),[cursor,setCursor]=useState('')
 const [category,setCategory]=useState<Category>('ALL'),[audio,setAudio]=useState<string>()
 const [evidence,setEvidence]=useState<Data>()
 const [selected,setSelected]=useState<Entry>()
 async function openEvidence(id:string){
  const base='/voice/evidence/'+id
  const details=await request<Data>(base+'/details')
  const recording=await request<Blob>(base,undefined,{blob:true})
  setEvidence(details);setAudio(URL.createObjectURL(recording))
 }
 const params=new URLSearchParams({q:query,category})
 if(cursor)params.set('cursor',cursor)
 const history=useQuery<Page<Entry>>('/history/timeline?'+params,epoch)
 const recent=useQuery<{items:Data[]}>(category==='DECISION'?'/reviews/recent':null,epoch)
 const [pending,setPending]=useState('')
 async function recover(id:string){
  const path='/proposals/'+id
  const status=await request<Data>(path+'/voice/status',{})
  if(status.pending){setPending(id);return}
  setPending('')
  const latest=await request<Review>(path)
  if(latest.state==='PENDING'||latest.state==='STALE'||latest.state==='EXPIRED'){
   review(latest);return
  }
  done(await request<Data>(path+'/outcome'))
 }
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
  {category==='DECISION'&&<details className="card">
   <summary>{t('Recover recent reviews','हाल की समीक्षाएँ देखें','ఇటీవలి సమీక్షలను చూడండి')}</summary>
   <ErrorBox error={recent.error} retry={recent.refresh}/>
   {recent.data?.items.map(item=><div key={item.id} className="stack">
    <strong>{actionLabel(t,item.action)} · {date(item.updated_at)}</strong>
    {pending===item.id&&<p role="status">{t('Recording in progress. Check again shortly.','रिकॉर्डिंग जारी है। फिर जाँचें।','రికార్డింగ్ జరుగుతోంది. మళ్లీ చూడండి.')}</p>}
    <button disabled={task.busy} onClick={()=>void task.run(()=>recover(item.id))}>{item.outcome??t('Check review','समीक्षा देखें','సమీక్ష చూడండి')}</button>
   </div>)}
  </details>}
  {!selected&&<ErrorBox error={task.error}/>}
  <ErrorBox error={history.error} retry={history.refresh}/>
  {history.loading&&<Loading/>}
  {history.data?.items.length===0&&<p>{category==='CONVERSATION'?t('No conversations found.','कोई बातचीत नहीं मिली।','సంభాషణలు దొరకలేదు.'):t('No records found.','कोई रिकॉर्ड नहीं मिला।','రికార్డులు దొరకలేదు.')}</p>}
  {history.data?.items.map(entry=>{
   const r=entry.details
   return <article className="card" key={entry.id}>
    <div className="spread"><span>{date(entry.created_at)}</span><small>{statusText(t,r.status)}</small></div>
    {r.proposal_action&&<strong>{actionLabel(t,r.proposal_action)}</strong>}
    {(r.locale||r.error_code)&&<small>{r.locale} {r.error_code}</small>}
    {r.original_text&&<p>{r.original_text}</p>}
    {r.provider_transcript&&<p>{t('Recognized','पहचाना गया','గుర్తించిన వచనం')} · {r.provider_transcript}</p>}
    {r.corrected_text&&<p>{t('Corrected','सुधारा गया','సవరించిన వచనం')} · {r.corrected_text}</p>}
    {r.response_text&&<p>{r.response_text}</p>}
    {!!r.snapshot?.cards?.length&&<details><summary>{t('Historical result','उस समय का परिणाम','అప్పటి ఫలితం')}</summary>
     {r.snapshot.cards.map((card,i)=><Fields key={i} data={visible(card.kind==='REVIEW'?card.data.canonical_display:card.data)}/>)}
    </details>}
    {r.snapshot?.task_ref&&<button disabled={task.busy} onClick={()=>void task.run(async()=>{
     await request('/wishu/history/'+entry.id+'/resume',{})
     resumed()
    })}>{t('Resume in Wishu','Wishu में जारी रखें','Wishuలో కొనసాగించండి')}</button>}
    {r.commodity&&<p>{r.commodity} · {kg(r.qty_kg)} · {money(r.total_paise)}</p>}
    {entry.category==='CONVERSATION'&&<button onClick={()=>{task.clear();setSelected(entry)}}>{t('Clear conversation entry','बातचीत हटाएँ','సంభాషణను తొలగించండి')}</button>}
    {r.evidence_id&&<button disabled={task.busy} onClick={()=>void task.run(()=>openEvidence(r.evidence_id!))}>{t('Open decision recording','निर्णय की रिकॉर्डिंग खोलें','నిర్ణయ రికార్డింగ్ తెరవండి')}</button>}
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
  {audio&&<Dialog title={t('Decision recording','निर्णय की रिकॉर्डिंग','నిర్ణయ రికార్డింగ్')} close={()=>{setAudio(undefined);setEvidence(undefined)}}>
   {evidence&&<>
    <strong>{t('Original recording verified','मूल रिकॉर्डिंग सत्यापित','అసలు రికార్డింగ్ ధృవీకరించబడింది')}</strong>
    <Fields data={{...evidence,review:undefined}}/>
    <h3>{t('Reviewed terms','जाँची गई शर्तें','సమీక్షించిన నిబంధనలు')}</h3>
    <Fields data={{action:evidence.review.action,...evidence.review.canonical_display}}/>
   </>}
   <audio aria-label={t('Decision recording','निर्णय की रिकॉर्डिंग','నిర్ణయ రికార్డింగ్')} src={audio} controls/>
  </Dialog>}
 </section>
}
