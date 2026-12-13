import {DialogueHistory} from '../features/History'
import {Mic} from 'lucide-react'
import type {Selection} from '../features/WishuCard'
import {Voice} from '../features/Voice'
import {useState,useEffect} from 'react'
import {Sprout,House,ChartNoAxesCombined,Handshake,UserRound,ShoppingBasket,Target,Wallet,History,Store,NotebookText,Ellipsis,ArrowRight,RefreshCw} from 'lucide-react'
import {Brand,Languages,ErrorBox,Dialog,date,money,kg,Loading} from '../components/ui'
import {Profile} from '../auth/Account'
import type {Me,Language} from '../auth/types'
import {request,useAction,useQuery,type Page} from '../api'
import {useT} from '../i18n'
import {Market,Produce,ProduceSummary} from '../features/Market'
import {Offers,SupplySearch} from '../features/Offers'
import {ReviewDialog,type Review,type Data,Fields} from '../features/Review'
import {Goals,type OpenReview} from '../features/Goals'
import {Quotes} from '../features/Quotes'
import {Compare} from '../features/Earnings'
import {Admin,Demand} from '../features/Support'

type Navigate=(screen:string)=>void
function Activity({go,epoch,orders=false}:{go:Navigate;epoch:number;orders?:boolean}){
 const t=useT(),[cursor,setCursor]=useState('')
 const q=useQuery<Page<Data>>((orders?'/agreements':'/activity')+(cursor?'?cursor='+cursor:''),epoch)
 const [receipt,view]=useState<Data>(),task=useAction()
 return <section className="stack"><div className="spread"><h1>{orders?t('Orders','ऑर्डर','ఆర్డర్లు'):t('Activity','गतिविधि','కార్యకలాపం')}</h1>
 <button onClick={q.refresh}><RefreshCw size={17}/>{t('Refresh','ताज़ा करें','మళ్లీ చూడండి')}</button></div>
 {!orders&&<button onClick={()=>go('history')}>{t('My History','मेरा इतिहास','నా చరిత్ర')}</button>}
 <ErrorBox error={q.error||task.error}/>{q.loading&&<Loading/>}
 {q.data?.items.length===0&&<article className="card">{t('No records yet.','अभी कोई रिकॉर्ड नहीं है।','ఇంకా రికార్డులు లేవు.')}</article>}
 {q.data?.items.map(r=><article className="card" key={r.id}>
 {orders?<><h3>{r.commodity} · {date(r.committed_at)}</h3><p>{kg(r.qty_kg)} × {money(r.rate_paise_per_kg)} / kg · {money(r.total_paise)}</p>
 <button disabled={task.busy} onClick={()=>void task.run(async()=>view(await request('/agreements/'+r.id)))}>{t('View receipt','रसीद देखें','రసీదు చూడండి')}</button></>:<>
 <div className="spread"><h3>{r.event_type.replaceAll('_',' ')}</h3><small>{date(r.created_at)}</small></div><Fields data={r.safe_payload??{}}/>
 {r.entity_kind==='AGREEMENT'?<button onClick={()=>void task.run(async()=>view(await request('/agreements/'+r.entity_id)))}>{t('View receipt','रसीद देखें','రసీదు చూడండి')}</button>:r.entity_kind==='OFFER'?<button onClick={()=>go('offers')}>{t('Offers','प्रस्ताव','ఆఫర్లు')}</button>:null}</>}
 </article>)}
 <div className="row">{cursor&&<button onClick={()=>setCursor('')}>{t('Latest','नवीनतम','తాజావి')}</button>}{q.data?.next_cursor&&<button onClick={()=>setCursor(q.data!.next_cursor!)}>{t('Next','आगे','తదుపరి')}</button>}</div>
 {receipt&&<Dialog title={t('Agreement receipt','समझौता रसीद','ఒప్పంద రసీదు')} close={()=>view(undefined)}><Fields data={receipt}/></Dialog>}</section>
}
function Home({me,epoch,go,review}:{me:Me;epoch:number;go:Navigate;review:OpenReview}){
 const t=useT(),seller=me.role==='SELLER'
 const offers=useQuery<Page<Data>>('/offers',epoch),goals=useQuery<Page<Data>>(seller?null:'/buyer/goals',epoch)
 const pending=offers.data?.items.filter(r=>r.state==='OPEN'&&(r.can_approve||r.consent_required))??[]
 return <><div><small>{me.locality.office_name}, {me.locality.state} · {date(new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Kolkata'}).format(new Date()))}</small>
 <h1>{t('Welcome','स्वागत है','స్వాగతం')}, {me.display_name}</h1></div>
 <ErrorBox error={offers.error||goals.error}/>
 {pending.length>0&&<><h2>{t('Needs your decision','आपके निर्णय की ज़रूरत है','మీ నిర్ణయం కావాలి')}</h2>
 {pending.map(r=><article className="card" key={r.id}><div className="spread"><h3>{r.commodity}</h3><small>{date(r.terms.expires_at)}</small></div>
 <p>{seller?r.buyer:r.seller} · {kg(r.terms.qty_kg)} · {money(r.terms.total_paise)}</p><button className="primary" onClick={()=>go('offers')}>{t('Review offer','प्रस्ताव जाँचें','ఆఫర్ చూడండి')}<ArrowRight size={18}/></button></article>)}</>}
 {seller?<><ProduceSummary epoch={epoch} review={review} go={go}/><Market me={me}/></>:<article className="card"><h2>{t('Your goals','आपके लक्ष्य','మీ లక్ష్యాలు')}</h2>
 {goals.data?.items.slice(0,4).map(g=><div key={g.id}><h3>{g.commodity} · {kg(g.qty_kg)}</h3><small>{g.status} · {kg(g.progress.committed_qty_kg)} {t('agreed','सहमति','ఒప్పందం')}</small></div>)}
 <button className="primary" onClick={()=>go('goals')}>{t('Plan a purchase','खरीद की योजना','కొనుగోలు ప్రణాళిక')}<ArrowRight size={18}/></button></article>}</>
}

export type ShellProps={me:Me,onSession:(me:Me)=>void,logout:()=>void}
export default function Shell({me,onSession,logout}:ShellProps){
 const t=useT(),task=useAction()
 const [screen,setScreen]=useState('home'),[epoch,refresh]=useState(0),[more,toggleMore]=useState(false)
 const [review,setReview]=useState<{view:Review;after?:(r:Data)=>void}>(),[outcome,setOutcome]=useState<Data>()
 const show:OpenReview=(view,after)=>setReview({view,after})
 function language(language:Language){
  void task.run(async()=>onSession(await request<Me>('/me/preferences',{expected_version:me.version,patch:{language}},{method:'PATCH'})))
 }
 function done(result:Data){
  setOutcome(result);review?.after?.(result.recorded_action_outcome)
  setReview(undefined);refresh(n=>n+1)
 }
 function go(next:string){select(undefined);setVoice(false);setScreen(next);setOutcome(undefined);toggleMore(false);refresh(n=>n+1)}
 useEffect(()=>{window.scrollTo(0,0)},[screen])
 const seller=me.role==='SELLER',admin=me.role==='ADMIN'
 const routes=[{id:'home',label:t('Home','होम','హోమ్'),Icon:House},
 ...(admin?[]:[
 seller?{id:'produce',label:t('Produce','उपज','పంటలు'),Icon:Sprout}:{id:'goals',label:t('My Plan','मेरी योजना','నా ప్రణాళిక'),Icon:Target},
 {id:'offers',label:t('Offers','प्रस्ताव','ఆఫర్లు'),Icon:Handshake},
 seller?{id:'market',label:t('Market','मंडी','మార్కెట్'),Icon:ChartNoAxesCombined}:{id:'supply',label:t('Find produce','उपज खोजें','పంటలు వెతకండి'),Icon:ShoppingBasket},
 {id:'demand',label:seller?t('Opportunities','अवसर','అవకాశాలు'):t('Public demand','सार्वजनिक माँग','బహిరంగ డిమాండ్'),Icon:Store},
 ...(!seller?[{id:'quotes',label:t('Private quotes','निजी भाव','వ్యక్తిగత కోట్స్'),Icon:NotebookText}]:[]),
 {id:'compare',label:seller?t('Earnings','आय','ఆదాయం'):t('Compare','तुलना','పోల్చండి'),Icon:Wallet},
 {id:'orders',label:t('Orders','ऑर्डर','ఆర్డర్లు'),Icon:NotebookText},
 {id:'activity',label:t('Activity','गतिविधि','కార్యకలాపం'),Icon:History},
 {id:'history',label:t('My History','मेरा इतिहास','నా చరిత్ర'),Icon:History}
 ]),
 {id:'profile',label:t('Profile','प्रोफ़ाइल','ప్రొఫైల్'),Icon:UserRound}]
 const moreLabel=t('More','और','మరిన్ని')
 function nav(r:typeof routes[number]){return <button key={r.id} aria-current={screen===r.id?'page':undefined} onClick={()=>go(r.id)}><r.Icon size={20}/>{r.label}</button>}
 const links=[...routes]; if(seller)[links[2],links[3]]=[links[3],links[2]]
 const [voice,setVoice]=useState(false),[selection,select]=useState<Selection>()
 const [wide,setWide]=useState(()=>matchMedia('(min-width: 1280px)').matches)
 useEffect(()=>{
  const media=matchMedia('(min-width: 1280px)')
  const resize=()=>{setWide(media.matches);setVoice(false)}
  media.addEventListener('change',resize)
  return ()=>media.removeEventListener('change',resize)
 },[])
 function speak(target?:Selection){
  if(target)select(target)
  if(wide)document.querySelector<HTMLTextAreaElement>('.wishu-panel textarea')?.focus()
  else setVoice(true)
 }
 const primary=admin?[routes[0]]:seller?[routes[0],routes[1],routes[2]]:[routes[0],routes[3],routes[1]]
 const voiceLabel=t('Speak to Wishu','Wishu से बोलें','Wishu తో మాట్లాడండి')
 const role=admin?'Admin':seller?t('Farmer','किसान','రైతు'):t('Buyer','खरीदार','కొనుగోలుదారు')
 return <div className="workspace-shell">
  <aside className="sidebar"><Brand/><nav aria-label="Workspace">{links.map(nav)}</nav><div className="self"><strong>{me.display_name}</strong><small>{role} · {me.locality?.office_name}</small></div></aside>
  <div className="workspace-main">
   <header className="spread"><div className="mobile-brand"><Brand/></div><div className="desktop-info"><strong>{role}</strong> · {me.locality?.district}</div>
   <div className="row"><Languages lang={me.language} set={language}/>{!admin&&<button className="wishu-desktop primary" onClick={()=>speak()}><Mic size={18}/>{voiceLabel}</button>}<nav aria-label="Account"><button className="avatar" aria-label={routes.at(-1)!.label} onClick={()=>go('profile')}>{me.display_name.slice(0,2).toUpperCase()}</button></nav></div></header>
   <main className="page stack">
    <ErrorBox error={task.error}/>
    {outcome&&<div role="status" data-testid="action-outcome" className={'notice '+(outcome.current_state_status==='UNKNOWN'?'': ['COMMITTED','PUBLISHED','RENEWED','CONSENT_GRANTED','CLOSED'].includes(outcome.recorded_action_outcome.status)?'success':['FAILED','EXPIRED','STALE'].includes(outcome.recorded_action_outcome.status)?'danger':'')}>
    {outcome.recorded_action_outcome.status==='CONSENT_GRANTED'&&selection?.kind==='LISTING'?
     <button onClick={()=>speak()}>{t('Consent recorded. Ask Wishu to prepare the offer separately.','सहमति दर्ज हुई। Wishu से अलग से प्रस्ताव तैयार कराएँ।','సమ్మతి నమోదైంది. ఆఫర్ విడిగా సిద్ధం చేయమని Wishuని అడగండి.')}</button>:
     outcome.current_state_status==='NOT_APPLICABLE'?outcome.recorded_action_outcome.status:<div><strong>{t('Current offer','वर्तमान प्रस्ताव','ప్రస్తుత ఆఫర్')} · {outcome.current_offer_state?.state??t('Unknown','अज्ञात','తెలియదు')}</strong><small>{t('Recorded action','दर्ज कार्रवाई','నమోదైన చర్య')} · {outcome.recorded_action_outcome.status}</small></div>}</div>}
    {screen==='home'&&!admin&&<button className="primary" onClick={()=>{select(undefined);speak()}}><Mic size={22}/>{t('Ask Wishu by voice','Wishu से बोलकर पूछें','మాట్లాడి Wishuని అడగండి')}</button>}
    {screen==='home'&&(admin?<Admin/>:<Home me={me} epoch={epoch} go={go} review={show}/>)}
    {screen==='produce'&&<Produce me={me} epoch={epoch} review={show}/>}
    {screen==='market'&&<Market me={me}/>}
    {screen==='supply'&&<SupplySearch speak={speak} epoch={epoch} review={show}/>}
    {screen==='goals'&&<Goals me={me} epoch={epoch} review={show}/>}
    {screen==='offers'&&<Offers speak={speak} epoch={epoch} review={show}/>}
    {screen==='profile'&&<Profile me={me} onSession={onSession} logout={logout}/>}
    {screen==='quotes'&&<Quotes epoch={epoch}/>}
    {screen==='demand'&&<Demand me={me} epoch={epoch} review={show}/>}
    {screen==='compare'&&<Compare me={me} epoch={epoch}/>}
    {screen==='activity'&&<Activity key="activity" go={go} epoch={epoch}/>}
    {screen==='orders'&&<Activity key="orders" go={go} epoch={epoch} orders/>}
    {screen==='history'&&<DialogueHistory resumed={()=>{go('home');speak()}} epoch={epoch} review={show} done={done}/>}
   </main>
  </div>
  <nav className="bottom" aria-label="Workspace">{primary.slice(0,2).map(nav)}{!admin&&<button aria-label={voiceLabel} className="wishu-mobile" onClick={()=>speak()}><Mic size={23}/>Wishu</button>}{primary.slice(2).map(nav)}{!admin&&<button onClick={()=>toggleMore(true)}><Ellipsis size={20}/>{moreLabel}</button>}</nav>
  {more&&<Dialog title={moreLabel} close={()=>toggleMore(false)}>{routes.filter(route=>!primary.includes(route)).map(nav)}</Dialog>}
  {(wide||voice)&&!admin&&<Voice key={[me.user_id,screen,me.language,selection?.id].join('/')} me={me}
    docked={wide} epoch={epoch} changed={()=>refresh(n=>n+1)} review={show} selection={selection} select={select}
    close={()=>setVoice(false)}/>}
  {review&&<ReviewDialog initial={review.view} close={()=>setReview(undefined)} done={done}/>}
 </div>
}
