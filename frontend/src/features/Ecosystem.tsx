import {Truck,ReceiptText,BadgeIndianRupee,BadgeCheck,Landmark,Umbrella,Warehouse,TrendingUp,CircleDashed} from 'lucide-react'
import {useT} from '../i18n'

/* Presentation-only roadmap. No routes, data, partners or transactions exist behind these cards. */
export function Ecosystem(){
 const t=useT()
 const items=[
  {Icon:Truck,title:t('Logistics & transport','लॉजिस्टिक्स और परिवहन','లాజిస్టిక్స్ & రవాణా'),body:t('Pickup coordination, transport quotes and delivery tracking.','पिकअप समन्वय, परिवहन भाव और डिलीवरी ट्रैकिंग।','పికప్ సమన్వయం, రవాణా కోట్‌లు, డెలివరీ ట్రాకింగ్.')},
  {Icon:ReceiptText,title:t('Tax & compliance','कर और अनुपालन','పన్ను & అనుసరణ'),body:t('Applicable taxation, documentation and invoicing support.','लागू कर, दस्तावेज़ और बिलिंग सहायता।','వర్తించే పన్నులు, పత్రాలు, ఇన్వాయిస్ సహాయం.')},
  {Icon:BadgeIndianRupee,title:t('Payments & settlement','भुगतान और निपटान','చెల్లింపులు & సెటిల్‌మెంట్'),body:t('Future payment processing and reconciliation.','भविष्य में भुगतान प्रक्रिया और मिलान।','భవిష్యత్ చెల్లింపు ప్రాసెసింగ్, సరిపోల్చడం.')},
  {Icon:BadgeCheck,title:t('Quality assurance','गुणवत्ता आश्वासन','నాణ్యత హామీ'),body:t('Produce grading, inspection and verified quality.','उपज ग्रेडिंग, निरीक्षण और प्रमाणित गुणवत्ता।','పంట గ్రేడింగ్, తనిఖీ, ధృవీకరించిన నాణ్యత.')},
  {Icon:Landmark,title:t('Financial services','वित्तीय सेवाएँ','ఆర్థిక సేవలు'),body:t('Partner-led credit and working capital.','साझेदारों के ज़रिए ऋण और कार्यशील पूँजी।','భాగస్వాముల ద్వారా రుణం, వర్కింగ్ క్యాపిటల్.')},
  {Icon:Umbrella,title:t('Insurance','बीमा','బీమా'),body:t('Agricultural produce and transit risk protection.','कृषि उपज और परिवहन जोखिम सुरक्षा।','వ్యవసాయ పంట, రవాణా ప్రమాద రక్షణ.')},
  {Icon:Warehouse,title:t('Storage & warehousing','भंडारण और गोदाम','నిల్వ & గిడ్డంగులు'),body:t('Storage discovery and availability.','भंडारण खोज और उपलब्धता।','నిల్వ కనుగొనడం, లభ్యత.')},
  {Icon:TrendingUp,title:t('Advanced market intelligence','उन्नत बाज़ार जानकारी','అధునాతన మార్కెట్ విశ్లేషణ'),body:t('Historical trends and evidence-based forecasting.','ऐतिहासिक रुझान और साक्ष्य-आधारित पूर्वानुमान।','చారిత్రక ధోరణులు, ఆధారాలతో అంచనాలు.')},
 ]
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
