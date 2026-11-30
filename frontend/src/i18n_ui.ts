// Strings for the redesigned interface (stage, pipeline, price ticket, two-key approval, deal explainer).
// English is the fallback for any key missing in another language.
const en = {
  hero_kicker: "Voice · Prices · Fair deals",
  hero_title: "Ask the mandi. In your language.",
  hero_sub: "Real Agmarknet prices, a local AI that runs on this computer, and deals that need both people to approve.",
  hood_title: "What runs when you speak",
  hood_asr: "Whisper hears you", hood_asr_d: "Speech to text in English, Hindi and Telugu, on this computer",
  hood_llm: "Qwen3 picks the step", hood_llm_d: "A local model chooses one allowed action. Code fills in every number",
  hood_data: "Agmarknet prices", hood_data_d: "Government of India mandi reports, with date and source",
  hood_deal: "Two-key deals", hood_deal_d: "Nothing is committed until both people approve the same terms",
  pipe_heard: "Heard", pipe_understood: "Understood", pipe_checked: "Checked", pipe_ran: "Ran", pipe_answered: "Answered",
  pipe_direct: "Direct price lookup", pipe_llm: "Local AI", pipe_rules: "Simple rules", pipe_guard: "Safety check",
  pipe_allowed: "Allowed", pipe_needs_tap: "Needs your tap", pipe_waiting: "Working…",
  ticket_label: "Reported wholesale price", per_kg_short: "/ kg", per_q: "per quintal", reported: "Reported", day_old: "day old", days_old: "days old", today_word: "today",
  range_low: "Lowest", range_mid: "Middle", range_high: "Highest", markets_n: "markets", source_chip: "Agmarknet · Govt of India",
  provenance: "Where this number comes from", not_offer: "A reference price from mandi reports, not a buyer's offer.",
  two_key: "Two-key approval", key_you: "Your approval", key_other: "Their approval", fingerprint: "Terms fingerprint",
  explain_title: "How a deal works here", explain_sub: "Every step is a tap you make. Nothing is committed for you.",
  ex_list: "List", ex_list_d: "Say what you sell. Check the market price first.",
  ex_match: "Match", ex_match_d: "Buyers nearby find your listing.",
  ex_offer: "Offer", ex_offer_d: "Offers and counteroffers, with exact totals.",
  ex_both: "Both approve", ex_both_d: "Both people tap Approve on identical terms.",
  ex_receipt: "Receipt", ex_receipt_d: "Stock updates and both get the same receipt.",
};
type UiKey = keyof typeof en;

const hi: Partial<Record<UiKey, string>> = {
  hero_kicker: "आवाज़ · भाव · सही सौदा",
  hero_title: "मंडी से पूछिए। अपनी भाषा में।",
  hero_sub: "Agmarknet के असली भाव, इसी कंप्यूटर पर चलने वाला AI, और ऐसे सौदे जिन्हें दोनों लोग मंज़ूर करते हैं।",
  hood_title: "बोलने पर क्या चलता है",
  hood_asr: "Whisper सुनता है", hood_asr_d: "अंग्रेज़ी, हिंदी और तेलुगु में आवाज़ से शब्द, इसी कंप्यूटर पर",
  hood_llm: "Qwen3 कदम चुनता है", hood_llm_d: "स्थानीय मॉडल एक अनुमत काम चुनता है। हर संख्या कोड भरता है",
  hood_data: "Agmarknet भाव", hood_data_d: "भारत सरकार की मंडी रिपोर्ट, तारीख और स्रोत के साथ",
  hood_deal: "दो-चाबी सौदा", hood_deal_d: "दोनों लोग वही शर्तें मंज़ूर करें, तभी सौदा पक्का",
  pipe_heard: "सुना", pipe_understood: "समझा", pipe_checked: "जाँचा", pipe_ran: "चलाया", pipe_answered: "जवाब",
  pipe_direct: "सीधा भाव", pipe_llm: "स्थानीय AI", pipe_rules: "सरल नियम", pipe_guard: "सुरक्षा जाँच",
  pipe_allowed: "अनुमत", pipe_needs_tap: "आपकी मंज़ूरी चाहिए", pipe_waiting: "काम चल रहा है…",
  ticket_label: "रिपोर्ट किया गया थोक भाव", per_kg_short: "/ किलो", per_q: "प्रति क्विंटल", reported: "रिपोर्ट", day_old: "दिन पुराना", days_old: "दिन पुराना", today_word: "आज",
  range_low: "सबसे कम", range_mid: "बीच का", range_high: "सबसे ज़्यादा", markets_n: "मंडियाँ", source_chip: "Agmarknet · भारत सरकार",
  provenance: "यह भाव कहाँ से आया", not_offer: "मंडी रिपोर्ट का संदर्भ भाव, खरीदार का प्रस्ताव नहीं।",
  two_key: "दो-चाबी मंज़ूरी", key_you: "आपकी मंज़ूरी", key_other: "उनकी मंज़ूरी", fingerprint: "शर्तों की पहचान",
  explain_title: "यहाँ सौदा कैसे होता है", explain_sub: "हर कदम आपका टैप है। आपकी जगह कुछ पक्का नहीं होता।",
  ex_list: "लिस्ट करें", ex_list_d: "बताइए क्या बेचना है। पहले मंडी भाव देखिए।",
  ex_match: "मेल", ex_match_d: "पास के खरीदार आपकी लिस्टिंग देखते हैं।",
  ex_offer: "प्रस्ताव", ex_offer_d: "प्रस्ताव और जवाबी प्रस्ताव, सही कुल के साथ।",
  ex_both: "दोनों मंज़ूर", ex_both_d: "दोनों लोग एक जैसी शर्तों पर मंज़ूर दबाते हैं।",
  ex_receipt: "रसीद", ex_receipt_d: "स्टॉक घटता है और दोनों को एक ही रसीद मिलती है।",
};

const te: Partial<Record<UiKey, string>> = {
  hero_kicker: "స్వరం · ధరలు · న్యాయమైన ఒప్పందం",
  hero_title: "మార్కెట్‌ను అడగండి. మీ భాషలో.",
  hero_sub: "Agmarknet నిజమైన ధరలు, ఈ కంప్యూటర్‌లోనే నడిచే AI, ఇద్దరూ ఆమోదించినప్పుడే జరిగే ఒప్పందాలు.",
  hood_title: "మీరు మాట్లాడినప్పుడు ఏం నడుస్తుంది",
  hood_asr: "Whisper వింటుంది", hood_asr_d: "ఇంగ్లీష్, హిందీ, తెలుగులో మాట నుండి అక్షరాలు, ఈ కంప్యూటర్‌లోనే",
  hood_llm: "Qwen3 దశను ఎంచుకుంటుంది", hood_llm_d: "స్థానిక మోడల్ ఒక అనుమతించిన పని ఎంచుకుంటుంది. ప్రతి సంఖ్యను కోడ్ నింపుతుంది",
  hood_data: "Agmarknet ధరలు", hood_data_d: "భారత ప్రభుత్వ మార్కెట్ నివేదికలు, తేదీ, మూలంతో",
  hood_deal: "రెండు-తాళాల ఒప్పందం", hood_deal_d: "ఇద్దరూ ఒకే షరతులు ఆమోదించే వరకు ఏదీ ఖరారు కాదు",
  pipe_heard: "విన్నది", pipe_understood: "అర్థం", pipe_checked: "తనిఖీ", pipe_ran: "నడిపింది", pipe_answered: "జవాబు",
  pipe_direct: "నేరుగా ధర", pipe_llm: "స్థానిక AI", pipe_rules: "సాధారణ నియమాలు", pipe_guard: "భద్రతా తనిఖీ",
  pipe_allowed: "అనుమతి ఉంది", pipe_needs_tap: "మీ ఆమోదం కావాలి", pipe_waiting: "పని జరుగుతోంది…",
  ticket_label: "నమోదైన టోకు ధర", per_kg_short: "/ కిలో", per_q: "క్వింటాల్‌కు", reported: "నమోదు", day_old: "రోజు పాతది", days_old: "రోజులు పాతది", today_word: "ఈ రోజు",
  range_low: "తక్కువ", range_mid: "మధ్య", range_high: "ఎక్కువ", markets_n: "మార్కెట్లు", source_chip: "Agmarknet · భారత ప్రభుత్వం",
  provenance: "ఈ సంఖ్య ఎక్కడి నుండి వచ్చింది", not_offer: "మార్కెట్ నివేదికల సూచన ధర, కొనుగోలుదారు ఆఫర్ కాదు.",
  two_key: "రెండు-తాళాల ఆమోదం", key_you: "మీ ఆమోదం", key_other: "వారి ఆమోదం", fingerprint: "షరతుల గుర్తు",
  explain_title: "ఇక్కడ ఒప్పందం ఎలా జరుగుతుంది", explain_sub: "ప్రతి దశ మీరు చేసే నొక్కు. మీ తరఫున ఏదీ ఖరారు కాదు.",
  ex_list: "లిస్ట్", ex_list_d: "మీరు ఏం అమ్ముతారో చెప్పండి. ముందు మార్కెట్ ధర చూడండి.",
  ex_match: "జత", ex_match_d: "దగ్గరలోని కొనుగోలుదారులు మీ లిస్టింగ్ చూస్తారు.",
  ex_offer: "ఆఫర్", ex_offer_d: "ఆఫర్లు, ప్రతి ఆఫర్లు, ఖచ్చితమైన మొత్తంతో.",
  ex_both: "ఇద్దరి ఆమోదం", ex_both_d: "ఇద్దరూ ఒకే షరతులపై ఆమోదించు నొక్కుతారు.",
  ex_receipt: "రసీదు", ex_receipt_d: "స్టాక్ తగ్గుతుంది, ఇద్దరికీ ఒకే రసీదు.",
};

const DICT: Record<string, Partial<Record<UiKey, string>>> = { en, hi, te };
export function ui(lang: string, key: UiKey): string { return DICT[lang]?.[key] ?? en[key]; }
export type { UiKey };
