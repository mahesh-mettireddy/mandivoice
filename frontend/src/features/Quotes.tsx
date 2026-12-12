import {useEffect,useRef,useState,type FormEvent} from 'react'
import {request,useAction,useCreate,useOptions} from '../api'
import {Rupees,paise,parseRupees,rupeeInput} from '../components/Rupees'
import {Dialog,ErrorBox,kg,money,Loading} from '../components/ui'
import {useT} from '../i18n'
import {Catalogue} from './Market'

type Choice=boolean|null
type Row={supplier_label:string;qty_kg:number|null;divisible:Choice}
type Editable=Row&{price:string}
type Item=Row&{id:string;confirmed:boolean;rate_paise_per_kg:number|null}
type Batch={id:string;version:number;commodity_id:string;commodity:string;status:string;qty_kg:number|null;budget_mode:string;budget_paise:number|null;allow_multiple:Choice;rows:Item[]}
type Plan={batch_id:string;version:number;qty_kg:number;total_paise:number;shortage_kg:number;considered:{quote_id:string;supplier_label:string;reason:string}[];selected:{quote_id:string;supplier_label:string;qty_kg:number;total_paise:number}[]}
const empty:Editable={supplier_label:'',qty_kg:null,price:'',divisible:null}
const endpoint='/buyer/quotes'
const choice=(value:string):Choice=>value==='yes'?true:value==='no'?false:null
const choiceKey=(value:Choice)=>value===null?'':value?'yes':'no'

function ChoiceField({label,value,change}:{label:string;value:Choice;change:(value:Choice)=>void}){
 const t=useT()
 return <label>{label}<select value={choiceKey(value)} onChange={e=>change(choice(e.target.value))}>
  <option value="">{t('Unknown','तय नहीं','తెలియదు')}</option><option value="yes">{t('Yes','हाँ','అవును')}</option><option value="no">{t('No','नहीं','కాదు')}</option>
 </select></label>
}

function pastedRows(input:string):Editable[]|null{
 const rows:Editable[]=[]
 for(const line of input.split(/\r?\n/).filter(s=>s.trim())){
  const parts=line.split('\t').map(x=>x.trim())
  const [supplier_label,qty='',price='',split='']=parts
  if(parts.length>4||!supplier_label||supplier_label.length>100||qty&&(!/^\d+$/.test(qty)||Number(qty)<1||Number(qty)>1000000)
   ||price&&parseRupees(price,'rate')===null||!['yes','no',''].includes(split.toLowerCase()))return null
  rows.push({supplier_label,qty_kg:qty?Number(qty):null,price,divisible:choice(split.toLowerCase())})
 }
 return rows.length?rows:null
}

export function Quotes({epoch}:{epoch:number}){
 const t=useT(),list=useOptions<Batch>(endpoint+'?limit=100',epoch),create=useCreate(),task=useAction()
 const [editing,setEditing]=useState<Batch>(),[show,setShow]=useState(false),[crop,setCrop]=useState('')
 const [rows,setRows]=useState<Editable[]>([]),[mode,setMode]=useState('UNKNOWN'),[split,setSplit]=useState<Choice>(null)
 const [plan,setPlan]=useState<Plan>(),[discard,setDiscard]=useState<Batch>()
 const [paste,setPaste]=useState(''),[invalid,setInvalid]=useState(false)
 const requestId=useRef(0)
 useEffect(()=>{requestId.current++;setPlan(undefined);setDiscard(undefined)},[epoch])
 const unknown=t('Unknown','तय नहीं','తెలియదు')
 const label=(value:Choice)=>value===null?unknown:value?t('Yes','हाँ','అవును'):t('No','नहीं','కాదు')
 const splitLabel=t('Combine quotes','भाव मिलाएँ','ధరలు కలపండి')
 const divisible=t('Partial quantities allowed','कम मात्रा उपलब्ध','కొంత పరిమాణం అనుమతి')
 const cancel=t('Cancel','रद्द करें','రద్దు')
 function clear(){requestId.current++;setPlan(undefined)}
 function open(batch?:Batch){
  clear();task.clear();setEditing(batch);setCrop(batch?.commodity_id??'');setMode(batch?.budget_mode??'UNKNOWN')
  setRows(batch?.rows.map(row=>({supplier_label:row.supplier_label,qty_kg:row.qty_kg,price:rupeeInput(row.rate_paise_per_kg),divisible:row.divisible}))??[{...empty}])
  setSplit(batch?.allow_multiple??null);setInvalid(false);setPaste('');setShow(true)
 }
 function submit(e:FormEvent<HTMLFormElement>){
  e.preventDefault()
  const f=new FormData(e.currentTarget),q=String(f.get('goal')||'')
  const input={commodity_id:crop,qty_kg:q?Number(q):null,budget_mode:mode,
   budget_paise:mode==='CAPPED'?paise(String(f.get('cap')),'total'):null,allow_multiple:split,
   rows:rows.map(({price,...row})=>({...row,rate_paise_per_kg:price?paise(price,'rate'):null}))}
  void task.run(async()=>{
   if(editing)await request(endpoint+'/'+editing.id,{...input,expected_version:editing.version},{method:'PATCH'})
   else await create(endpoint,input)
   setShow(false);list.refresh()
  })
 }
 function editRow(i:number,change:Partial<Editable>){setRows(rows.map((row,j)=>i===j?{...row,...change}:row))}
 function append(){
  const input=pastedRows(paste)
  const original=rows.length===1&&JSON.stringify(rows[0])===JSON.stringify(empty)?[]:rows
  if(!input||input.length+original.length>100){setInvalid(true);return}
  setInvalid(false);setRows([...original,...input]);setPaste('')
 }
 function calculate(batch:Batch){
  clear()
  const ticket=requestId.current
  void task.run(async()=>{
   const result=await request<Plan>(endpoint+'/'+batch.id+'/plan?expected_version='+batch.version,{})
   if(requestId.current===ticket&&batch.id===result.batch_id&&batch.version===result.version)setPlan(result)
  })
 }
 return <section className="stack"><div className="spread"><h2>{t('Private quotes','निजी भाव','వ్యక్తిగత ధరలు')}</h2>
  <button className="primary" disabled={task.busy} onClick={()=>show?setShow(false):open()}>{show?cancel:t('Add quotes','भाव जोड़ें','ధరలు జోడించండి')}</button></div>
  <p className="notice">{t('Your private estimates are unverified. They cannot be used to send an offer.','ये निजी भाव असत्यापित हैं। इनसे प्रस्ताव नहीं भेजा जा सकता।','ఈ వ్యక్తిగత ధరలు ధృవీకరించలేదు. వీటితో ఆఫర్ పంపలేరు.')}</p>
  <ErrorBox error={task.error||list.error} retry={list.error?list.refresh:undefined}/>
  {show?<form className="card stack" key={editing?.id??'new'} onSubmit={submit}>
   <Catalogue value={crop} select={setCrop}/>
   <label>{t('Target quantity in kg','लक्ष्य किलो में','లక్ష్యం కిలోల్లో')}<input name="goal" type="number" min={1} max={1000000} step={1} defaultValue={editing?.qty_kg??''}/></label>
   <label>{t('Budget','बजट','బడ్జెట్')}<select name="budget" value={mode} onChange={e=>setMode(e.target.value)}><option value="UNKNOWN">{unknown}</option><option value="CAPPED">{t('Set maximum','सीमा तय करें','పరిమితి')}</option><option value="UNLIMITED">{t('No maximum','कोई सीमा नहीं','పరిమితి లేదు')}</option></select></label>
   {mode==='CAPPED'&&<label>{t('Maximum budget (₹ total)','कुल बजट (₹)','మొత్తం బడ్జెట్ (₹)')}<Rupees kind="total" name="cap" required defaultValue={rupeeInput(editing?.budget_paise)}/></label>}
   <ChoiceField label={splitLabel} value={split} change={setSplit}/>
   <details><summary>{t('Paste a table','तालिका चिपकाएँ','పట్టిక అతికించండి')}</summary>
    <label>{t('Tab-separated supplier, kg, ₹/kg and yes/no. Leave unknowns blank.','टैब से अलग विक्रेता, किलो, ₹/किलो, yes/no। अज्ञात खाली रखें।','ట్యాబ్‌తో సరఫరాదారు, కిలోలు, ₹/కిలో, yes/no. తెలియనివి ఖాళీగా ఉంచండి.')}<textarea value={paste} maxLength={20000} onChange={e=>setPaste(e.target.value)}/></label>
    <button type="button" onClick={append}>{t('Add pasted rows','पंक्तियाँ जोड़ें','వరుసలు జోడించండి')}</button>
    {invalid&&<p role="alert">{t('Check columns and values. Limit 100 rows.','मान और कॉलम जाँचें। सीमा 100 पंक्तियाँ।','నిలువు వరుసలు, విలువలు పరిశీలించండి. గరిష్ఠం 100 వరుసలు.')}</p>}</details>
   {rows.map((row,i)=><fieldset className="card stack" key={i}><legend>{t('Quote','भाव','ధర')} {i+1}</legend>
    <label>{t('Supplier label','विक्रेता का नाम','సరఫరాదారు పేరు')}<input required maxLength={100} value={row.supplier_label} onChange={e=>editRow(i,{supplier_label:e.target.value})}/></label>
    <label>{t('Quantity in kg','मात्रा किलो में','పరిమాణం కిలోల్లో')}<input type="number" min={1} max={1000000} step={1} value={row.qty_kg??''} onChange={e=>editRow(i,{qty_kg:e.target.value?Number(e.target.value):null})}/></label>
    <label>{t('Price (₹/kg)','दाम (₹/किलो)','ధర (₹/కిలో)')}<Rupees kind="rate" value={row.price} onChange={e=>editRow(i,{price:e.target.value})}/></label>
    <ChoiceField label={divisible} value={row.divisible} change={v=>editRow(i,{divisible:v})}/>
    {rows.length>1&&<button type="button" onClick={()=>setRows(rows.filter((_,j)=>i!==j))}>{t('Remove quote','भाव हटाएँ','ధర తీసేయండి')}</button>}</fieldset>)}
   <div className="row"><button type="button" disabled={rows.length>=100} onClick={()=>setRows([...rows,{...empty}])}>{t('Add another quote','और भाव जोड़ें','మరొక ధర జోడించండి')}</button>
   <button className="primary" disabled={task.busy||!!paste.trim()}>{t('Save privately','निजी रखें','వ్యక్తిగతంగా భద్రపరచండి')}</button></div>
  </form>:<>
   {list.loading&&<Loading/>}
   {list.data?.items.length===0&&<p>{t('You have no private quotes yet.','कोई निजी भाव नहीं है।','వ్యక్తిగత ధరలు లేవు.')}</p>}
   {list.data?.items.map(batch=><article className="card stack" key={batch.id}>
    <h3>{batch.commodity} · {kg(batch.qty_kg)} · v{batch.version}</h3>
    <p>{t('Budget','बजट','బడ్జెట్')} · {batch.budget_mode==='CAPPED'?money(batch.budget_paise):batch.budget_mode==='UNKNOWN'?unknown:t('No maximum','सीमा नहीं','పరిమితి లేదు')} · {splitLabel} · {label(batch.allow_multiple)}</p>
    {batch.rows.map(row=><div className="stack card" key={row.id}>
     <strong>{row.supplier_label} · {kg(row.qty_kg)} · {money(row.rate_paise_per_kg)}/kg</strong>
     <p>{divisible} · {label(row.divisible)}</p>
     {row.confirmed?<small>{t('Confirmed','पुष्टि हुई','ధృవీకరించారు')}</small>:<button disabled={task.busy||!row.qty_kg||!row.rate_paise_per_kg||row.divisible===null} onClick={()=>{
      clear();void task.run(async()=>{await request(endpoint+'/'+batch.id+'/confirm',{row_ids:[row.id],expected_version:batch.version});list.refresh()})
     }}>{t('Confirm batch and this row','समूह और इस भाव की पुष्टि करें','సమూహం, ఈ ధర ధృవీకరించండి')}</button>}
    </div>)}
    <div className="row">
     <button disabled={task.busy} onClick={()=>open(batch)}>{t('Edit quotes','भाव बदलें','ధరలు సవరించండి')}</button>
     <button disabled={task.busy||batch.status!=='CONFIRMED'||batch.allow_multiple===null||!batch.qty_kg||batch.budget_mode==='UNKNOWN'} onClick={()=>calculate(batch)}>{t('Calculate plan','योजना बनाएँ','ప్రణాళిక తయారు చేయండి')}</button>
     <button disabled={task.busy} onClick={()=>{clear();setDiscard(batch)}}>{t('Discard batch','समूह हटाएँ','సమూహం తీసేయండి')}</button>
    </div>
    {plan?.batch_id===batch.id&&plan.version===batch.version&&<div className="notice"><h3>{t('Quote plan','भाव की योजना','ధరల ప్రణాళిక')}</h3>
     <p>{kg(plan.qty_kg)} · {money(plan.total_paise)} · {t('Short','कमी','లోటు')} {kg(plan.shortage_kg)}</p>
     {plan.selected.map(row=><p key={row.quote_id}>{row.supplier_label} · {kg(row.qty_kg)} · {money(row.total_paise)}</p>)}
     {plan.considered.filter(r=>r.reason!=='USER_CONFIRMED').map(row=><p key={row.quote_id}>{row.supplier_label} · {row.reason==='FIXED_PACK'?t('Whole lot excluded','पूरा लॉट शामिल नहीं','మొత్తం లాట్ మినహాయింపు'):t('Unconfirmed','अपुष्ट','ధృవీకరించలేదు')}</p>)}
    </div>}
   </article>)}
  </>}
  {discard&&<Dialog title={t('Discard this batch?','यह समूह हटाएँ?','ఈ సమూహం తీసేయాలా?')} locked={task.busy} close={()=>setDiscard(undefined)}>
   <p>{discard.commodity} · {kg(discard.qty_kg)} · {discard.rows.length} {t('quotes','भाव','ధరలు')}</p>
   <ErrorBox error={task.error}/>
   <button disabled={task.busy} onClick={()=>void task.run(async()=>{await request(endpoint+'/'+discard.id+'/discard',{expected_version:discard.version});setDiscard(undefined);list.refresh()})}>{t('Discard','हटाएँ','తీసేయండి')}</button>
  </Dialog>}
 </section>
}
