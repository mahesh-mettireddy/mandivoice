import {Truck,ReceiptText,BadgeIndianRupee,BadgeCheck,Landmark,Umbrella,Warehouse,TrendingUp,CircleDashed,PackageCheck,FileText} from 'lucide-react'
import {useT} from '../i18n'

/* Presentation-only roadmap. No routes, data, partners or transactions exist behind these cards. */
function useItems(){
 const t=useT()
 return [
  {Icon:Truck,title:t('Logistics & transport','लॉजिस्टिक्स और परिवहन','లాజిస్టిక్స్ & రవాణా'),body:t('Pickup coordination, transport quotes and delivery tracking.','पिकअप समन्वय, परिवहन भाव और डिलीवरी ट्रैकिंग।','పికప్ సమన్వయం, రవాణా కోట్‌లు, డెలివరీ ట్రాకింగ్.')},
  {Icon:ReceiptText,title:t('Tax & compliance','कर और अनुपालन','పన్ను & అనుసరణ'),body:t('Applicable taxation, documentation and invoicing support.','लागू कर, दस्तावेज़ और बिलिंग सहायता।','వర్తించే పన్నులు, పత్రాలు, ఇన్వాయిస్ సహాయం.')},
  {Icon:BadgeIndianRupee,title:t('Payments & settlement','भुगतान और निपटान','చెల్లింపులు & సెటిల్‌మెంట్'),body:t('Future payment processing and reconciliation.','भविष्य में भुगतान प्रक्रिया और मिलान।','భవిష్యత్ చెల్లింపు ప్రాసెసింగ్, సరిపోల్చడం.')},
  {Icon:BadgeCheck,title:t('Quality assurance','गुणवत्ता आश्वासन','నాణ్యత హామీ'),body:t('Produce grading, inspection and verified quality.','उपज ग्रेडिंग, निरीक्षण और प्रमाणित गुणवत्ता।','పంట గ్రేడింగ్, తనిఖీ, ధృవీకరించిన నాణ్యత.')},
  {Icon:Landmark,title:t('Financial services','वित्तीय सेवाएँ','ఆర్థిక సేవలు'),body:t('Partner-led credit and working capital.','साझेदारों के ज़रिए ऋण और कार्यशील पूँजी।','భాగస్వాముల ద్వారా రుణం, వర్కింగ్ క్యాపిటల్.')},
  {Icon:Umbrella,title:t('Insurance','बीमा','బీమా'),body:t('Agricultural produce and transit risk protection.','कृषि उपज और परिवहन जोखिम सुरक्षा।','వ్యవసాయ పంట, రవాణా ప్రమాద రక్షణ.')},
  {Icon:Warehouse,title:t('Storage & warehousing','भंडारण और गोदाम','నిల్వ & గిడ్డంగులు'),body:t('Storage discovery and availability.','भंडारण खोज और उपलब्धता।','నిల్వ కనుగొనడం, లభ్యత.')},
  {Icon:TrendingUp,title:t('Advanced market intelligence','उन्नत बाज़ार जानकारी','అధునాతన మార్కెట్ విశ్లేషణ'),body:t('Historical trends and evidence-based forecasting.','ऐतिहासिक रुझान और साक्ष्य-आधारित पूर्वानुमान।','చారిత్రక ధోరణులు, ఆధారాలతో అంచనాలు.')},
  {Icon:PackageCheck,title:t('Fulfilment & delivery coordination','पूर्ति और डिलीवरी समन्वय','సరఫరా & డెలివరీ సమన్వయం'),body:t('Coordinating collection, hand-over and delivery confirmation after an agreement.','समझौते के बाद संग्रह, सौंपने और डिलीवरी की पुष्टि का समन्वय।','ఒప్పందం తర్వాత సేకరణ, అప్పగింత, డెలివరీ నిర్ధారణ సమన్వయం.')},
  {Icon:FileText,title:t('Documentation & invoicing','दस्तावेज़ और बिलिंग','పత్రాలు & ఇన్‌వాయిసింగ్'),body:t('Partner-issued invoices and trade documents. The receipt today records agreed terms only.','भागीदार द्वारा जारी बिल और व्यापार दस्तावेज़। आज की रसीद केवल तय शर्तें दर्ज करती है।','భాగస్వాములు జారీ చేసే ఇన్‌వాయిసులు, వాణిజ్య పత్రాలు. నేటి రసీదు అంగీకరించిన నిబంధనలను మాత్రమే నమోదు చేస్తుంది.')},
 ]
}

/* Compact, secondary strip shown after a committed agreement. Presentation only. */
export function BeyondAgreement({note=true}:{note?:boolean}){
 const t=useT(),items=useItems()
 return <details className="beyond" data-testid="beyond-agreement">
  <summary><span><strong>{t('Beyond the Agreement — MandiVoice Ecosystem','समझौते के आगे — MandiVoice इकोसिस्टम','ఒప్పందం తర్వాత — MandiVoice ఎకోసిస్టమ్')}</strong>
   <small>{t('Planned · Not active. Future specialised providers may handle these.','योजना में · सक्रिय नहीं। भविष्य में विशेष सेवा प्रदाता इन्हें संभाल सकते हैं।','ప్రణాళికలో · సక్రియం కాదు. భవిష్యత్తులో ప్రత్యేక సేవా ప్రదాతలు వీటిని నిర్వహించవచ్చు.')}</small></span></summary>
  {note&&<p className="small">{t('This receipt records agreed commercial terms. It is not proof of payment, delivery, tax compliance or verified quality.','यह रसीद तय व्यापारिक शर्तें दर्ज करती है। यह भुगतान, डिलीवरी, कर अनुपालन या जाँची गई गुणवत्ता का प्रमाण नहीं है।','ఈ రసీదు అంగీకరించిన వాణిజ్య నిబంధనలను నమోదు చేస్తుంది. ఇది చెల్లింపు, డెలివరీ, పన్ను అనుసరణ లేదా ధృవీకరించిన నాణ్యతకు రుజువు కాదు.')}</p>}
  <ul className="beyond-grid">{items.map(({Icon,title})=><li key={title} className="beyond-item" data-testid="beyond-item" aria-disabled="true">
   <Icon size={18} aria-hidden="true"/><span>{title}<span className="sr-only"> · {t('Planned','योजना में','ప్రణాళికలో')}</span></span></li>)}</ul>
 </details>
}

export function Ecosystem(){
 const t=useT(),items=useItems()
 return <section className="stack ecosystem" data-testid="ecosystem-page">
  <div className="eco-hero">
   <p className="eyebrow">{t('Product roadmap','उत्पाद रोडमैप','ఉత్పత్తి రోడ్‌మ్యాప్')}</p>
   <h1>{t('MandiVoice Ecosystem','MandiVoice इकोसिस्टम','MandiVoice ఎకోసిస్టమ్')}</h1>
   <p>{t('Where MandiVoice can grow after trade agreements. None of these services is active: nothing here moves money, goods, documents or claims.','व्यापार समझौतों के बाद MandiVoice कहाँ बढ़ सकता है। इनमें से कोई सेवा सक्रिय नहीं है: यहाँ से न पैसा, न माल, न दस्तावेज़, न दावे चलते हैं।','వ్యాపార ఒప్పందాల తర్వాత MandiVoice ఎలా విస్తరించవచ్చు. ఇవేవీ సక్రియంగా లేవు: ఇక్కడ డబ్బు, సరుకు, పత్రాలు, క్లెయిమ్‌లు ఏవీ జరగవు.')}</p>
  </div>
  <ul className="eco-grid">{items.map(({Icon,title,body})=><li key={title} className="eco-card" data-testid="ecosystem-card">
   <span className="eco-icon" aria-hidden="true"><Icon size={22}/></span>
   <h3>{title}</h3><p>{body}</p>
   <span className="planned"><CircleDashed size={14} aria-hidden="true"/>{t('Planned · Not active','योजना में · सक्रिय नहीं','ప్రణాళికలో · సక్రియం కాదు')}</span>
  </li>)}</ul>
 </section>
}
