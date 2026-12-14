import {DialogueHistory} from '../features/History'
import type {Selection} from '../features/WishuCard'
import {Voice} from '../features/Voice'
import {useState,useEffect} from 'react'
import {Sprout,ChartNoAxesCombined,Handshake,UserRound,ShoppingBasket,Target,Wallet,History,Store,NotebookText,Ellipsis,Mic,LayoutGrid,Compass,ClipboardList,ArrowLeft} from 'lucide-react'
import {Brand,Languages,ErrorBox,Dialog,date} from '../components/ui'
import {Profile} from '../auth/Account'
import type {Me,Language} from '../auth/types'
import {request,useAction} from '../api'
import {useT} from '../i18n'
import {Market,Produce} from '../features/Market'
import {Offers,SupplySearch} from '../features/Offers'
import {ReviewDialog,type Review,type Data} from '../features/Review'
import {Goals,type OpenReview} from '../features/Goals'
import {Quotes} from '../features/Quotes'
import {Compare} from '../features/Earnings'
import {Admin,Demand} from '../features/Support'
import {Activity,Overview} from '../features/Workspace'
import {Ecosystem} from '../features/Ecosystem'

export type ShellProps={me:Me,onSession:(me:Me)=>void,logout:()=>void}
export default function Shell({me,onSession,logout}:ShellProps){
 const t=useT(),task=useAction()
 const seller=me.role==='SELLER',admin=me.role==='ADMIN'
 const [screen,setScreen]=useState(admin?'workspace':'home'),[epoch,refresh]=useState(0),[more,toggleMore]=useState(false)
 const [review,setReview]=useState<{view:Review;after?:(r:Data)=>void}>(),[outcome,setOutcome]=useState<Data>()
 const [voice,setVoice]=useState(false),[selection,select]=useState<Selection>()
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
 /* Inside the workspace Wishu opens as a sheet; on Home it is the page. Never both. */
 function speak(target?:Selection){
  if(target)select(target)
  if(screen==='home')document.querySelector<HTMLButtonElement>('[data-testid="wishu-mic-button"]')?.focus()
  else setVoice(true)
 }
 const routes=[{id:'workspace',label:t('Overview','सारांश','అవలోకనం'),Icon:LayoutGrid},
 ...(admin?[]:[
 seller?{id:'produce',label:t('Produce','उपज','పంటలు'),Icon:Sprout}:{id:'goals',label:t('My Plan','मेरी योजना','నా ప్రణాళిక'),Icon:Target},
 {id:'offers',label:t('Offers','प्रस्ताव','ఆఫర్లు'),Icon:Handshake},
 seller?{id:'market',label:t('Market','मंडी','మార్కెట్'),Icon:ChartNoAxesCombined}:{id:'supply',label:t('Find produce','उपज खोजें','పంటలు వెతకండి'),Icon:ShoppingBasket},
 {id:'demand',label:seller?t('Opportunities','अवसर','అవకాశాలు'):t('Public demand','सार्वजनिक माँग','బహిరంగ డిమాండ్'),Icon:Store},
 ...(!seller?[{id:'quotes',label:t('Private quotes','निजी भाव','వ్యక్తిగత కోట్స్'),Icon:NotebookText}]:[]),
 {id:'compare',label:seller?t('Earnings','आय','ఆదాయం'):t('Compare','तुलना','పోల్చండి'),Icon:Wallet},
 {id:'orders',label:t('Orders','ऑर्डर','ఆర్డర్లు'),Icon:ClipboardList},
 {id:'activity',label:t('Activity','गतिविधि','కార్యకలాపం'),Icon:History},
 {id:'history',label:t('My History','मेरा इतिहास','నా చరిత్ర'),Icon:History},
 {id:'ecosystem',label:t('Ecosystem','इकोसिस्टम','ఎకోసిస్టమ్'),Icon:Compass},
 ]),
 {id:'profile',label:t('Profile','प्रोफ़ाइल','ప్రొఫైల్'),Icon:UserRound}]
 const moreLabel=t('More','और','మరిన్ని')
 function nav(r:typeof routes[number],prefix='nav-'){return <button key={r.id} aria-current={screen===r.id?'page':undefined} onClick={()=>go(r.id)} data-testid={prefix+r.id}><r.Icon size={20} aria-hidden="true"/>{r.label}</button>}
 const primary=admin?[routes[0]]:[routes[0],routes[1],routes[2]]
 const role=admin?'Admin':seller?t('Farmer','किसान','రైతు'):t('Buyer','खरीदार','కొనుగోలుదారు')
 const initials=me.display_name.slice(0,2).toUpperCase()
 const today=date(new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Kolkata'}).format(new Date()))
 const avatar=<button className="avatar" aria-label={t('Profile','प्रोफ़ाइल','ప్రొఫైల్')} onClick={()=>go('profile')} data-testid="profile-avatar-button">{initials}</button>
 const explained=outcome&&!(outcome.recorded_action_outcome.status==='CONSENT_GRANTED'&&selection?.kind==='LISTING')&&outcomeText(t,outcome)
 const notice=outcome&&<div role="status" data-testid="action-outcome" className={'notice '+(outcome.current_state_status==='UNKNOWN'?'': ['COMMITTED','PUBLISHED','RENEWED','CONSENT_GRANTED','CLOSED'].includes(outcome.recorded_action_outcome.status)?'success':['FAILED','EXPIRED','STALE'].includes(outcome.recorded_action_outcome.status)?'danger':'')}>
    {outcome.recorded_action_outcome.status==='CONSENT_GRANTED'&&selection?.kind==='LISTING'?
     <button onClick={()=>speak()}>{t('Consent recorded. Ask Wishu to prepare the offer separately.','सहमति दर्ज हुई। Wishu से अलग से प्रस्ताव तैयार कराएँ।','సమ్మతి నమోదైంది. ఆఫర్ విడిగా సిద్ధం చేయమని Wishuని అడగండి.')}</button>:
     outcome.current_state_status==='NOT_APPLICABLE'?outcome.recorded_action_outcome.status:<div><strong>{t('Current offer','वर्तमान प्रस्ताव','ప్రస్తుత ఆఫర్')} · {outcome.current_offer_state?.state??t('Unknown','अज्ञात','తెలియదు')}</strong><small>{t('Recorded action','दर्ज कार्रवाई','నమోదైన చర్య')} · {outcome.recorded_action_outcome.status}</small></div>}</div>
 const reviewDialog=review&&<ReviewDialog initial={review.view} close={()=>{setReview(undefined);refresh(n=>n+1)}} done={done}/>

 if(screen==='home'&&!admin){
  const hints=seller?[t('Tomato price in my market','मेरी मंडी में टमाटर का भाव','నా మార్కెట్‌లో టమాటా ధర'),t('I have 200 kg onion at ₹30 per kg','मेरे पास 200 किलो प्याज़ ₹30 प्रति किलो है','నా దగ్గర 200 కిలోల ఉల్లి కిలో ₹30')]
   :[t('Buy 500 kg tomato within ₹14,000','₹14,000 में 500 किलो टमाटर खरीदना है','₹14,000 లో 500 కిలోల టమాటా కొనాలి'),t('Tomato price in my market','मेरी मंडी में टमाटर का भाव','నా మార్కెట్‌లో టమాటా ధర')]
  const greeting=<div className="stage-greeting">
   <p className="eyebrow">{role} · {me.locality?.district} · {today}</p>
   <h1 data-testid="home-greeting">{t('Namaste','नमस्ते','నమస్తే')}, {me.display_name}</h1>
   <p>{seller?t('Ask about prices, describe your produce or check your offers.','भाव पूछें, अपनी उपज बताएँ या प्रस्ताव देखें।','ధరలు అడగండి, మీ పంట చెప్పండి లేదా ఆఫర్లు చూడండి.')
    :t('Tell Wishu what you need. It plans across farmers within your budget.','Wishu को बताएँ क्या चाहिए। यह आपके बजट में किसानों से योजना बनाता है।','మీకు ఏమి కావాలో Wishu కి చెప్పండి. మీ బడ్జెట్‌లో రైతుల నుండి ప్రణాళిక చేస్తుంది.')}</p>
  </div>
  return <div className="home-shell" data-testid="voice-home">
   <header className="home-top"><Brand/><div className="row tight">
    <Languages lang={me.language} set={language}/>
    <button className="workspace-link" onClick={()=>go('workspace')} data-testid="open-workspace-button"><LayoutGrid size={18} aria-hidden="true"/><span>{t('My Workspace','मेरा कार्यक्षेत्र','నా వర్క్‌స్పేస్')}</span></button>
    <nav aria-label="Account">{avatar}</nav></div></header>
   <main className="home-main"><ErrorBox error={task.error}/>{notice}{explained&&<p className="outcome-explained" data-testid="action-outcome-explained">{explained}</p>}
    <Voice key={[me.user_id,'home',me.language].join('/')} me={me} mode="home" epoch={epoch} changed={()=>refresh(n=>n+1)} review={show}
     selection={selection} select={select} close={()=>undefined} greeting={greeting} hints={hints}/>
   </main>
   <p className="home-foot">{t('Wishu understands · MandiVoice mediates · Software validates · You decide','Wishu समझता है · MandiVoice जोड़ता है · सॉफ़्टवेयर जाँचता है · फ़ैसला आपका','Wishu అర్థం చేసుకుంటుంది · MandiVoice అనుసంధానిస్తుంది · సాఫ్ట్‌వేర్ ధృవీకరిస్తుంది · నిర్ణయం మీది')}</p>
   {reviewDialog}
  </div>
 }

 const voiceLabel=t('Wishu','Wishu','Wishu')
 return <div className="workspace-shell">
  <aside className="sidebar"><Brand/>
   {!admin&&<button className="to-wishu" onClick={()=>go('home')} data-testid="sidebar-wishu-home"><Mic size={18} aria-hidden="true"/>{t('Back to Wishu','Wishu पर लौटें','Wishu కి తిరిగి')}</button>}
   <nav aria-label="Workspace">{routes.map(r=>nav(r))}</nav><div className="self"><strong>{me.display_name}</strong><small>{role} · {me.locality?.office_name}</small></div></aside>
  <div className="workspace-main">
   <header className="spread">
    <div className="mobile-brand row tight">{!admin&&<button className="plain" aria-label={t('Back to Wishu','Wishu पर लौटें','Wishu కి తిరిగి')} onClick={()=>go('home')}><ArrowLeft size={20}/></button>}<Brand/></div>
    <div className="desktop-info"><strong>{t('My Workspace','मेरा कार्यक्षेत्र','నా వర్క్‌స్పేస్')}</strong> · {role} · {me.locality?.district}</div>
    <div className="row tight"><Languages lang={me.language} set={language}/>
     {!admin&&<button className="primary wishu-desktop" onClick={()=>speak()} data-testid="workspace-ask-wishu-button"><Mic size={18} aria-hidden="true"/>{t('Speak to Wishu','Wishu से बोलें','Wishu తో మాట్లాడండి')}</button>}
     <nav aria-label="Account">{avatar}</nav></div></header>
   <main className="page stack">
    <ErrorBox error={task.error}/>{notice}{explained&&<p className="outcome-explained" data-testid="action-outcome-explained">{explained}</p>}
    {screen==='workspace'&&(admin?<Admin/>:<Overview me={me} epoch={epoch} go={go} review={show} talk={()=>go('home')}/>)}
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
    {screen==='history'&&<DialogueHistory resumed={()=>go('home')} epoch={epoch} review={show} done={done}/>}
    {screen==='ecosystem'&&<Ecosystem/>}
   </main>
  </div>
  <nav className="bottom" aria-label="Workspace">{primary.slice(0,2).map(r=>nav(r,'tab-'))}{!admin&&<button aria-label={t('Speak to Wishu','Wishu से बोलें','Wishu తో మాట్లాడండి')} className="wishu-mobile" onClick={()=>speak()} data-testid="bottom-wishu-button"><Mic size={24} aria-hidden="true"/><span>{voiceLabel}</span></button>}{primary.slice(2).map(r=>nav(r,'tab-'))}{!admin&&<button onClick={()=>toggleMore(true)} data-testid="nav-more"><Ellipsis size={20} aria-hidden="true"/>{moreLabel}</button>}</nav>
  {more&&<Dialog title={moreLabel} close={()=>toggleMore(false)}><div className="more-grid">{routes.filter(route=>!primary.includes(route)).map(r=>nav(r,'more-'))}</div></Dialog>}
  {voice&&!admin&&<Voice key={[me.user_id,me.language].join('/')} me={me}
    mode="sheet" epoch={epoch} changed={()=>refresh(n=>n+1)} review={show} selection={selection} select={select}
    close={()=>setVoice(false)}/>}
  {reviewDialog}
 </div>
}

/* Plain-language meaning of the server's recorded outcome codes. Wording only; the codes stay authoritative. */
function outcomeText(t:ReturnType<typeof useT>,o:Record<string,any>):string{
 if(o.current_state_status==='UNKNOWN')return t('Outcome unknown. Check My Offers before acting again.','परिणाम अज्ञात है। दोबारा कुछ करने से पहले मेरे प्रस्ताव देखें।','ఫలితం తెలియదు. మళ్ళీ చర్య తీసుకునే ముందు నా ఆఫర్లు చూడండి.')
 const m:Record<string,string>={
  COMMITTED:t('Agreement committed. Both parties approved the same terms. The receipt is in Orders.','समझौता पक्का हुआ। दोनों पक्षों ने समान शर्तें मंज़ूर कीं। रसीद ऑर्डर में है।','ఒప్పందం ఖరారైంది. ఇరువురూ ఒకే నిబంధనలు ఆమోదించారు. రసీదు ఆర్డర్లలో ఉంది.'),
  PENDING_OTHER_PARTY:t('Your approval is recorded. Waiting for the other party. This is not an agreement yet.','आपकी मंज़ूरी दर्ज हुई। दूसरे पक्ष की प्रतीक्षा है। यह अभी समझौता नहीं है।','మీ ఆమోదం నమోదైంది. అవతలి పక్షం కోసం వేచి ఉంది. ఇది ఇంకా ఒప్పందం కాదు.'),
  CONSENT_GRANTED:t('Consent recorded. No offer has been sent yet.','सहमति दर्ज हुई। अभी कोई प्रस्ताव नहीं भेजा गया।','సమ్మతి నమోదైంది. ఇంకా ఆఫర్ పంపలేదు.'),
  SUBMITTED:t('Offer submitted. Waiting for the other party. This is not an agreement yet.','प्रस्ताव भेजा गया। दूसरे पक्ष की प्रतीक्षा है। यह अभी समझौता नहीं है।','ఆఫర్ పంపబడింది. అవతలి పక్షం కోసం వేచి ఉంది. ఇది ఇంకా ఒప్పందం కాదు.'),
  COUNTERED:t('Counteroffer sent. Terms changed, so earlier approvals no longer apply.','जवाबी प्रस्ताव भेजा गया। शर्तें बदलीं, इसलिए पुरानी मंज़ूरियाँ लागू नहीं हैं।','కౌంటర్ ఆఫర్ పంపబడింది. నిబంధనలు మారాయి, కాబట్టి పాత ఆమోదాలు వర్తించవు.'),
  REJECTED:t('Offer rejected. No agreement was made.','प्रस्ताव अस्वीकार हुआ। कोई समझौता नहीं हुआ।','ఆఫర్ తిరస్కరించబడింది. ఒప్పందం జరగలేదు.'),
  WITHDRAWN:t('Offer withdrawn. No agreement was made.','प्रस्ताव वापस लिया गया। कोई समझौता नहीं हुआ।','ఆఫర్ ఉపసంహరించబడింది. ఒప్పందం జరగలేదు.'),
  PUBLISHED:t('Listing published. Buyers can now see it.','बिक्री प्रकाशित हुई। खरीदार अब इसे देख सकते हैं।','ప్రకటన ప్రచురించబడింది. కొనుగోలుదారులు ఇప్పుడు చూడగలరు.'),
  RENEWED:t('Listing availability extended.','बिक्री की अवधि बढ़ाई गई।','ప్రకటన గడువు పొడిగించబడింది.'),
  CLOSED:t('Closed. No new offers can be made on it.','बंद हुआ। इस पर नए प्रस्ताव नहीं आ सकते।','మూసివేయబడింది. దీనిపై కొత్త ఆఫర్లు రావు.'),
  REPLACED:t('Listing replaced with the reviewed details.','बिक्री जाँचे गए विवरण से बदली गई।','ప్రకటన పరిశీలించిన వివరాలతో మార్చబడింది.'),
  STALE:t('The record changed before your decision. Nothing was recorded. Review the latest version.','आपके निर्णय से पहले रिकॉर्ड बदल गया। कुछ दर्ज नहीं हुआ। नया संस्करण देखें।','మీ నిర్ణయానికి ముందే రికార్డు మారింది. ఏదీ నమోదు కాలేదు. తాజా వెర్షన్ చూడండి.'),
  EXPIRED:t('This review expired. Nothing was recorded.','यह समीक्षा समाप्त हो गई। कुछ दर्ज नहीं हुआ।','ఈ సమీక్ష గడువు ముగిసింది. ఏదీ నమోదు కాలేదు.'),
  FAILED:t('The action did not complete. Nothing was changed.','कार्रवाई पूरी नहीं हुई। कुछ नहीं बदला।','చర్య పూర్తి కాలేదు. ఏదీ మారలేదు.')}
 return m[String(o.recorded_action_outcome?.status)]??''
}
