import { useRef, useState, type FormEvent } from 'react'
import {ArrowRight,Eye,EyeOff,Search,Sprout,ShoppingBasket,LogOut,Check} from 'lucide-react'
import {request,useAction,type Page} from '../api'
import {useT} from '../i18n'
import {Brand,Languages,ErrorBox} from '../components/ui'
import type {Language,Area,Locality,Me,Place,Patch,ProducePickup} from './types'

export function placeLabel(place:Place){return [place.office_name,place.district,place.state,place.pin].join(', ')}
export function PlacePicker({publicLookup=false,onChange,onSelect}:{publicLookup?:boolean,onChange:(area:Area|null)=>void,onSelect?:(locality:Locality|null)=>void}){
 const t=useT(), [pin,setPin]=useState(''), [matches,setMatches]=useState<Locality[]>(), [id,setId]=useState('')
 const seq=useRef(0),task=useAction()
 const [place,setPlace]=useState({district:'',state:'',office_name:''}),[confirmed,confirm]=useState(false)
 function reset(){
  seq.current++;task.clear();setMatches(undefined);setId('');onChange(null);onSelect?.(null);confirm(false);setPlace({district:'',state:'',office_name:''})
 }
 function find(){
  reset()
  const attempt=seq.current
  void task.run(async()=>{
   const page=await request<Page<Locality>>(publicLookup?'/auth/register/localities':'/localities?pin='+pin,publicLookup?{pin}:undefined)
   if(attempt===seq.current)setMatches(page.items)
  })
 }
 const labels={office_name:t('Village or post office','गाँव या डाकघर','గ్రామం లేదా పోస్టాఫీసు'),district:t('District','ज़िला','జిల్లా'),state:t('State','राज्य','రాష్ట్రం')}
 return <div className="stack compact">
 <div className="row end"><label className="grow">{t('PIN code','पिन कोड','పిన్ కోడ్')}<input name="pin" value={pin} inputMode="numeric" autoComplete="postal-code" pattern="[1-9][0-9]{5}" required maxLength={6} onChange={e=>{reset();setPin(e.target.value.replace(/\D/g,''))}}/></label>
 <button type="button" disabled={task.busy||!/^[1-9]\d{5}$/.test(pin)} onClick={find}><Search size={18}/>{t('Find','खोजें','వెతకండి')}</button></div>
 <ErrorBox error={task.error}/>
 {matches&&(matches.length>0?<label>{t('Confirm your locality','अपना क्षेत्र चुनें','మీ ప్రాంతాన్ని ఎంచుకోండి')}<select value={id} required onChange={e=>{const next=e.target.value;setId(next);onChange(next?{locality_id:next}:null);onSelect?.(matches.find(m=>m.id===next)??null)}}><option value="">{t('Choose a locality','क्षेत्र चुनें','ప్రాంతం ఎంచుకోండి')}</option>{matches.map(m=><option value={m.id} key={m.id}>{placeLabel(m)}</option>)}</select></label>
 :publicLookup?<><p className="notice">{t('No directory match. Declare your locality below.','सूची में नहीं मिला। अपना क्षेत्र दर्ज करें।','జాబితాలో లేదు. మీ ప్రాంతం నమోదు చేయండి.')}</p>
 {(Object.keys(place) as (keyof typeof place)[]).map(k=><label key={k}>{labels[k]}<input required maxLength={90} value={place[k]} onChange={e=>{confirm(false);onChange(null);setPlace({...place,[k]:e.target.value})}}/></label>)}
 <label className="check"><input type="checkbox" required checked={confirmed} onChange={e=>{confirm(e.target.checked);onChange(e.target.checked?{declared_locality:{pin,...place,confirmed:true}}:null)}}/>{t('I confirm these details','मैं इन विवरणों की पुष्टि करता हूँ','ఈ వివరాలు సరైనవే')}</label></>:<p className="notice">{t('No match. Try a different PIN.','दूसरा पिन दर्ज करें।','వేరే పిన్ ప్రయత్నించండి.')}</p>)}
 </div>
}

type SessionProps={onSession:(me:Me)=>void}
export function SignIn({lang,setLang,onSession,expired}:{lang:Language,setLang:(l:Language)=>void,expired:boolean}&SessionProps){
 const t=useT(), [register,setRegister]=useState(false), [show,setShow]=useState(false),[area,setArea]=useState<Area|null>(null)
 const admin=location.pathname==='/admin'
 const task=useAction()
 function submit(e:FormEvent<HTMLFormElement>){
  e.preventDefault()
  const data=Object.fromEntries(new FormData(e.currentTarget))
  void task.run(async()=>{
   const body={username:String(data.username).trim(),password:data.password}
   const me=register?await request<Me>('/auth/register',{...body,...area,role:data.role,language:lang,display_name:data.display_name}):await request<Me>('/auth/login',body)
   onSession(me)
  })
 }
 return <div className="public">
 <header className="spread"><Brand/><Languages lang={lang} set={setLang}/></header>
 <main className="entry">
 <section className="intro" data-testid="landing-intro"><p className="eyebrow">{t('Farmer-first · Buyer-enabled · Voice-native','किसान पहले · खरीदार सक्षम · आवाज़ से','రైతు ముందు · కొనుగోలుదారుకు సాధనం · వాయిస్‌తో')}</p>
 <h1>{t('Your produce.','आपकी उपज।','మీ పంట.')}<br/>{t('Your price.','आपका दाम।','మీ ధర.')}<br/><em>{t('Your voice.','आपकी आवाज़।','మీ గొంతు.')}</em></h1>
 <p className="motto-tail">{t('Your agent. Your decision.','आपका सहायक। आपका फ़ैसला।','మీ సహాయకుడు. మీ నిర్ణయం.')}</p>
 <p>{t('Check mandi prices, find trading partners and review every offer in your language.','मंडी भाव देखें, व्यापारी खोजें और अपनी भाषा में हर प्रस्ताव जाँचें।','మండీ ధరలు చూడండి, వ్యాపారులను కనుగొనండి. మీ భాషలో ప్రతి ఆఫర్‌ను పరిశీలించండి.')}</p>
 <ul className="roles">
  <li><Sprout size={20} aria-hidden="true"/><span><strong>{t('Farmers','किसान','రైతులు')}</strong>{t('Historical mandi references, private drafts, publish when ready, approve every offer.','ऐतिहासिक मंडी भाव, निजी मसौदे, तैयार होने पर प्रकाशन, हर प्रस्ताव पर आपकी स्वीकृति।','చారిత్రక మండీ ధరలు, ప్రైవేట్ ముసాయిదాలు, సిద్ధమైనప్పుడు ప్రచురణ, ప్రతి ఆఫర్‌కు మీ ఆమోదం.')}</span></li>
  <li><ShoppingBasket size={20} aria-hidden="true"/><span><strong>{t('Buyers','खरीदार','కొనుగోలుదారులు')}</strong>{t('Plan across several farmers within a private budget and agree exact terms.','निजी बजट में कई किसानों से योजना बनाएँ और सटीक शर्तें तय करें।','ప్రైవేట్ బడ్జెట్‌లో పలువురు రైతుల నుండి ప్రణాళిక, ఖచ్చితమైన నిబంధనలపై ఒప్పందం.')}</span></li>
 </ul>
 <p className="wishu-line"><span className="wishu-mark" aria-hidden="true">W</span><span>{t('Wishu understands. MandiVoice mediates. Software validates. Humans decide.','Wishu समझता है। MandiVoice जोड़ता है। सॉफ़्टवेयर जाँचता है। फ़ैसला इंसान का।','Wishu అర్థం చేసుకుంటుంది. MandiVoice అనుసంధానిస్తుంది. సాఫ్ట్‌వేర్ ధృవీకరిస్తుంది. నిర్ణయం మనిషిదే.')}</span></p>
 <img src="/fields.svg" alt=""/></section>
 <section className="card auth stack">
 {!admin&&<div className="segments">{[false,true].map(r=><button key={String(r)} type="button" aria-pressed={register===r} disabled={task.busy} onClick={()=>{setRegister(r);setShow(false);task.clear();setArea(null)}}>{r?t('Register','खाता खोलें','నమోదు'):t('Sign in','साइन इन','సైన్ ఇన్')}</button>)}</div>}
 <h2>{admin?'Admin sign in':register?t('Create your account','अपना खाता बनाएँ','ఖాతా తెరవండి'):t('Welcome back','फिर से स्वागत है','మళ్ళీ స్వాగతం')}</h2>
 {expired&&<p role="alert" className="notice">{t('Session expired. Please sign in.','सत्र समाप्त हुआ। दोबारा साइन इन करें।','సెషన్ ముగిసింది. మళ్లీ సైన్ ఇన్ చేయండి.')}</p>}
 <form key={String(register)} onSubmit={submit} className="stack">
 {register&&<>
 <fieldset className="stack compact"><legend>{t('I am a','मेरी भूमिका','నేను')}</legend><div className="segments">
 <label><input type="radio" name="role" required value="SELLER"/><Sprout size={19}/>{t('Farmer','किसान','రైతు')}</label>
 <label><input type="radio" name="role" required value="BUYER"/><ShoppingBasket size={19}/>{t('Buyer','खरीदार','కొనుగోలుదారు')}</label></div>
 <small>{t('This role stays with your account.','यह भूमिका बदली नहीं जा सकती।','ఈ పాత్ర మార్చలేరు.')}</small></fieldset>
 <label>{t('Display name','आपका नाम','మీ పేరు')}<input autoComplete="name" name="display_name" required maxLength={64}/></label></>}
 <label>{t('Username','यूज़रनेम','వాడుకరి పేరు')}<input autoComplete="username" required name="username" minLength={3} maxLength={48} autoCapitalize="none" spellCheck={false}/></label>
 <div><label htmlFor="password">{t('Password','पासवर्ड','పాస్‌వర్డ్')}</label><div className="password">
 <input id="password" name="password" autoComplete={register?'new-password':'current-password'} type={show?'text':'password'} required minLength={8} maxLength={128}/>
 <button className="plain" type="button" aria-label={show?t('Hide password','पासवर्ड छिपाएँ','పాస్‌వర్డ్ దాచు'):t('Show password','पासवर्ड दिखाएँ','పాస్‌వర్డ్ చూపు')} onClick={()=>setShow(!show)}>{show?<EyeOff/>:<Eye/>}</button></div>
 {register&&<small>{t('At least 8 characters','कम से कम 8 अक्षर','కనీసం 8 అక్షరాలు')}</small>}</div>
 {register&&<><PlacePicker publicLookup onChange={setArea}/><small>{t('Your home area is separate from pickup locations.','आपका क्षेत्र और माल उठाने की जगह अलग हो सकती है।','మీ ప్రాంతం, సరుకు తీసుకునే ప్రదేశం వేరు కావచ్చు.')}</small></>}
 <ErrorBox error={task.error}/><button className="primary" disabled={task.busy||(register&&!area)}>{task.busy?'…':register?t('Create account','खाता बनाएँ','ఖాతా తెరవండి'):t('Sign in','साइन इन','సైన్ ఇన్')}<ArrowRight size={19}/></button>
 </form></section></main>
 </div>
}

export function Profile({me,onSession,logout}:{me:Me,logout:()=>void}&SessionProps){
 const t=useT(),task=useAction(),[area,setArea]=useState<Area|null>(null),[edit,setEdit]=useState(false),[saved,setSaved]=useState(false)
 function save(e:FormEvent<HTMLFormElement>){
  e.preventDefault()
  const form=new FormData(e.currentTarget),val=(k:string)=>String(form.get(k)??'').trim()
  const patch:Patch={display_name:val('display_name'),business_name:val('business_name')||null,communication_style:val('communication_style')||null,commodities:val('commodities')?val('commodities').split(',').map(s=>s.trim()).filter(Boolean):null,...area}
  if(me.role==='SELLER'){
   patch.produce_at_registered_locality=(!edit&&form.has('produceLocation'))||null
   patch.produce_pickup_mode=(val('collection') as ProducePickup)||null
  }
  void task.run(async()=>{
   const result=await request<Me>('/me/preferences',{expected_version:me.version,patch},{method:'PATCH'})
   onSession(result);setSaved(true);setEdit(false);setArea(null)
  })
 }
 return <article className="stack card">
 <div className="spread"><h2>{me.username}</h2><button onClick={logout}><LogOut size={18}/>{t('Sign out','साइन आउट','సైన్ అవుట్')}</button></div>
 <form className="stack" onSubmit={save} onChange={()=>setSaved(false)}>
 <label>{t('Display name','आपका नाम','మీ పేరు')}<input name="display_name" required maxLength={64} defaultValue={me.display_name}/></label>
 <div className="spread"><span>{placeLabel(me.locality)}</span><button type="button" onClick={()=>{setEdit(!edit);setArea(null)}}>{edit?t('Cancel','रद्द करें','రద్దు'):t('Change locality','क्षेत्र बदलें','ప్రాంతం మార్చండి')}</button></div>
 {edit&&<PlacePicker publicLookup onChange={setArea}/>}
 <h3>{t('Optional preferences','वैकल्पिक प्राथमिकताएँ','ఐచ్ఛిక ప్రాధాన్యతలు')}</h3>
 <small>{t('Clear a field and save to remove it.','हटाने के लिए खाली छोड़कर सहेजें।','తీసివేయడానికి ఖాళీ చేసి సేవ్ చేయండి.')}</small>
 {(['business_name','commodities','communication_style'] as const).map((k,i)=><label key={k}>{[t('Business name','व्यवसाय','వ్యాపారం'),t('Crops, separated by commas','फ़सलें, कॉमा से अलग','పంటలు, కామాతో వేరు చేయండి'),t('Communication style','बात करने का तरीका','మాట్లాడే విధానం')][i]}<input name={k} maxLength={[90,1275,100][i]} defaultValue={k==='commodities'?me.preferences.commodities?.join(', '):me.preferences[k]??''}/></label>)}
 {me.role==='SELLER'&&<fieldset className="stack">
  <legend>{t('New Wishu produce drafts','Wishu में नई उपज का मसौदा','కొత్త Wishu పంట ముసాయిదాలు')}</legend>
  {edit?<small>{t('Save your new locality first, then confirm where the produce is kept.',
    'पहले नया क्षेत्र सहेजें, फिर उपज की जगह की पुष्टि करें।','ముందుగా కొత్త ప్రాంతాన్ని సేవ్ చేసి, సరుకు ఉన్న స్థలాన్ని నిర్ధారించండి.')}</small>:
   <label className="row"><input type="checkbox" name="produceLocation" key={me.locality_id}
    defaultChecked={me.preferences.produce_at_registered_locality===true}/>
    {t('Use my registered locality as the produce location','मेरे पंजीकृत क्षेत्र को उपज का स्थान मानें','నా నమోదిత ప్రాంతాన్ని సరుకు స్థలంగా వాడండి')}</label>}
  <label>{t('Default collection method','माल प्राप्ति की पसंद','సేకరణ పద్ధతి')}
   <select name="collection" defaultValue={me.preferences.produce_pickup_mode??''}>
    <option value="">{t('Ask each time','हर बार पूछें','ప్రతిసారీ అడగండి')}</option>
    <option value="BUYER_PICKUP">{t('Buyer collects','खरीदार उठाएगा','కొనుగోలుదారు తీసుకుంటారు')}</option>
    <option value="SELLER_DELIVERY">{t('I deliver','मैं पहुँचाऊँगा','నేను చేరవేస్తాను')}</option>
    <option value="BOTH">{t('Either method','दोनों विकल्प','ఏ పద్ధతి అయినా')}</option>
   </select>
  </label>
 </fieldset>}
 {saved&&<span className="notice success" role="status"><Check/>{t('Saved','सहेजा गया','సేవ్ అయింది')}</span>}<ErrorBox error={task.error}/>
 <button className="primary" disabled={task.busy||(edit&&!area)}>{t('Save preferences','प्राथमिकताएँ सहेजें','సేవ్ చేయండి')}</button></form></article>
}
