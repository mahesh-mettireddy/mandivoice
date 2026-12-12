import {useState,type FormEvent} from 'react'
import {request,useAction,useQuery,type Page} from '../api'
import {date,Dialog,ErrorBox,Loading} from '../components/ui'
import {useT} from '../i18n'

type Entry = {
 id:string
 created_at:string
 status:string
 original_text?:string|null
 provider_transcript?:string|null
 corrected_text?:string|null
 response_text?:string|null
}

export function DialogueHistory(){
 const t=useT(),task=useAction()
 const [search,setSearch]=useState(''),[query,setQuery]=useState(''),[cursor,setCursor]=useState('')
 const [selected,setSelected]=useState<Entry>()
 const params=new URLSearchParams({q:query})
 if(cursor)params.set('cursor',cursor)
 const history=useQuery<Page<Entry>>('/wishu/history?'+params)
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
  <h2>{t('Wishu conversations','Wishu की बातचीत','Wishu సంభాషణలు')}</h2>
  <form onSubmit={find} className="row">
   <label>{t('Search conversations','बातचीत खोजें','సంభాషణలను వెతకండి')}
   <input value={search} maxLength={200} onChange={event=>setSearch(event.target.value)}/></label>
   <button>{t('Search','खोजें','వెతకండి')}</button>
  </form>
  <ErrorBox error={history.error} retry={history.refresh}/>
  {history.loading&&<Loading/>}
  {history.data?.items.length===0&&<p>{t('No conversations found.','कोई बातचीत नहीं मिली।','సంభాషణలు దొరకలేదు.')}</p>}
  {history.data?.items.map(entry=><article className="card" key={entry.id}>
   <div className="spread"><span>{date(entry.created_at)}</span><small>{entry.status}</small></div>
   {entry.original_text&&<p>{entry.original_text}</p>}
   {entry.provider_transcript&&<p>{t('Recognized','पहचाना गया','గుర్తించిన వచనం')} · {entry.provider_transcript}</p>}
   {entry.corrected_text&&<p>{t('Corrected','सुधारा गया','సవరించిన వచనం')} · {entry.corrected_text}</p>}
   {entry.response_text&&<p>{entry.response_text}</p>}
   <button onClick={()=>{task.clear();setSelected(entry)}}>{t('Clear conversation entry','बातचीत हटाएँ','సంభాషణను తొలగించండి')}</button>
  </article>)}
  <div className="row">
   {cursor&&<button onClick={()=>setCursor('')}>{t('Latest','नवीनतम','తాజావి')}</button>}
   {history.data?.next_cursor&&<button onClick={()=>setCursor(history.data!.next_cursor!)}>{t('Next','आगे','తదుపరి')}</button>}
  </div>
  {selected&&<Dialog title={t('Clear this entry?','यह बातचीत हटाएँ?','ఈ సంభాషణను తొలగించాలా?')} close={()=>setSelected(undefined)} locked={task.busy}>
   <p>{t('The conversation text will be removed. Agreements and their records stay in your account.','बातचीत हट जाएगी। समझौते और उनके रिकॉर्ड सुरक्षित रहेंगे।','సంభాషణ తొలగించబడుతుంది. ఒప్పందాలు, వాటి రికార్డులు ఖాతాలో ఉంటాయి.')}</p>
   <ErrorBox error={task.error}/>
   <button className="danger" onClick={clear} disabled={task.busy}>{t('Clear entry','हटाएँ','తొలగించండి')}</button>
  </Dialog>}
 </section>
}
