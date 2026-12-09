"use strict";
// Farmroute farmer app: no build step. Talks to the backend's /farmer/login, /farmer/me, /farmer/phone and
// /farmer/chat + /farmer/requests (asking the FPO for a change) routes only.
const API = (window.FARMER_API || "").replace(/\/$/, ""), STALE_H = 24, $ = s => document.querySelector(s);
const L = { en: {
 ppB:"Lot passport (QR)",ppT:"Lot passport",ppN:"Show this QR at the mandi. Anyone can scan it to check that Farmroute planned this lot and that it has not been changed.",ppFail:"Could not load your passport. Try again when you are online.",
 fee:"Operator fee",low:"If mandi prices fall about 10% or costs rise, you may get as little as {v}.",eyeOn:"Show PIN",eyeOff:"Hide PIN",pnAdd:"Notify me when my plan changes",pnOn:"Notifications are on for this phone.",pnOff:"Turn off notifications",pnBlock:"Notifications are blocked. Allow them in your phone settings.",pnOk:"Done. We will notify you when your plan changes.",pnGone:"Notifications turned off.",pnFail:"Could not turn on notifications. Try again.",login:"Log in",
 id:"Farmer ID",pin:"PIN",help:"Use the farmer ID and PIN from your FPO.",wrong:"Wrong farmer ID or PIN.",comes:"The truck is coming at",takes:"It takes your {kg} kg of {crop} to Mandi {m}.",changed:"Something changed for you since the last plan.",recv:"You receive about",est:"Estimate",listen:"Listen to everything",offer:"Check a trader's offer",day:"Your day",
 s1:"{t} Truck comes to your farm",s1b:"Have your produce ready.",s2:"Sold at Mandi {m}",s2b:"You do not need to go.",map:"Open on the map",s3:"Payment: about {v}",s3b:"Paid by your FPO after the sale.",how:"How this is worked out",upd:"Updated {t}. Works offline.",offl:"No signal. This is your card from {t}.",old:"This card is more than a day old. Do not rely on it.",maybe:"The plan may have changed since then. Check again when you have signal.",
 back:"Back",howT:"How your {v} is worked out",exact:"Exact",derived:"Derived",assumed:"Assumed",dExact:"You or your FPO entered this.",dDer:"Worked out from your numbers and the trip.",dAss:"A guess of what a trader would pay at your door. A real offer can differ.",doorsI:"Doorstep value",share:"Your share of the trip's extra",doorT:"Sell at your door",doorK:"No truck needed",
 doorB:"Hauling would not pay you more than selling to a trader here.",doorP:"Selling at your door pays about",perkg:"That is about {v} a kg. If a trader offers much less, call your FPO before you sell.",ntK:"No truck is free for you",ntT:"Not this time",ntB:"Your {crop} were not given a truck. Do not wait at your farm for one.",ntP:"If you sell at your door, about",askF:"Ask your FPO what to do next.",call:"Call your FPO",out:"Log out",qLabel:"Trader's offer (₹ per kg)",qHaul:"Send the truck: it pays you more than this offer.",
 qSell:"Take the offer: it is better than the truck.",qDoorOk:"This offer is fine for selling at your door.",qDoorLow:"This is below the usual door price (about {v} a kg). Call your FPO before you sell.",ok:"OK",refresh:"Check again",exT:"Please log in again",exB:"For your safety the app logged you out. Your PIN is still the same.",lkT:"Too many wrong PINs",lkB:"Wait 15 minutes and try again, or ask your FPO for a new PIN.",nrT:"Your plan is not ready",nrB:"Your FPO has not shared the plan yet. Please check again later.",npT:"You are not in today's plan",
 npB:"Your produce is not part of the plan your FPO shared. If you have produce to sell, ask your FPO.",nsT:"No signal",nsB:"There is no saved card on this phone. Connect to the internet and log in.",farmer:"Farmer",net:"Could not reach the server. Try again.",stop:"Stop",newVer:"New version ready. Tap here to update.",kgw:"kilograms",fmt:"Farmer ID must be a number and PIN 6 digits.",srv:"Server problem (code {c}). Ask your FPO.",dis:"Farmer login is not switched on at the server yet. Ask your FPO.",inst:"Install app",
 instIos:"To install: tap Share, then Add to Home Screen.",noVoice:"This phone has no English voice. Open Settings > Language > Text-to-speech and install one.",phT:"Get updates on SMS and WhatsApp",phB:"We will message you when your truck time or payout changes.",phL:"Mobile number",phHint:"You will get a code by SMS and WhatsApp to check this number.",phSend:"Send code",phSkip:"Not now",phBad:"Enter a 10-digit mobile number.",phWait:"Please wait a minute and try again.",phFail:"Could not send the code. Try again later or ask your FPO.",otT:"Enter the code",
 otB:"We sent a 6-digit code to {n} on SMS and WhatsApp.",otL:"6-digit code",otOk:"Confirm",otBad:"That code is not right. Check and try again.",otOld:"That code has expired. Go back and ask for a new one.",otMany:"Too many wrong codes. Send a new code.",otFmt:"The code is 6 digits.",otChg:"Change number",otAgain:"Send code again",phOk:"Done. Updates will come to {n} on SMS and WhatsApp.",phOn:"SMS and WhatsApp updates: {n}",phRm:"Stop updates",
 phRmQ:"Stop SMS and WhatsApp updates to this number?",phAdd:"Get SMS and WhatsApp updates",phOff:"Updates stopped. Your number is deleted.",chat:"Ask for a change",cTitle:"Ask for a change",cHint:"Tell your FPO what changed: how many kg you have, when your produce is ready, or that you will not sell this time. If your trader pays less, say so and ask to join the pooling.",cPh:"Example: 100 kg less",cSend:"Send",cUnd:"This is what I understood. Is it right?",cYes:"Yes, send to my FPO",cNo:"No, change it",cSent:"Sent to your FPO. The answer will show below.",
 cForm:"Use the form instead",cTxt:"Type a message instead",cFld:"What to change",cHow:"How",cVal:"Value",fQty:"Quantity",fReady:"Ready time",fDead:"Must leave by",hQs:"Make it (kg)",hQm:"Add (kg)",hQl:"Remove (kg)",hTs:"Set to (time)",
 hTm:"Later by (hours)",hTl:"Earlier by (hours)",cLlm:"I could not read that. Please use the form.",cBusy:"Please wait...",cMax:"You already have several requests waiting. Withdraw one below first.",cDup:"You already asked for exactly this.",cClosed:"Changes are not open right now. Please call your FPO.",cMany:"Too many messages. Please wait, or call your FPO.",cStale:"Your details changed. Please send your request again.",cFail:"Something went wrong. Please try again.",cMine:"Your requests",cNone:"No requests yet.",cWd:"Cancel this request",sP:"Waiting for your FPO",
 sA:"Approved",sR:"Not possible",sW:"Cancelled",sE:"Expired",r1:"Too late",r2:"Not possible",r3:"No space in the trucks",r4:"Your FPO could not do it",e0:"Tell me what to change: how many kg, or which time.",e1:"You gave the same item twice. Send one value for it.",e2:"Quantity must be more than 0 and at most {m} kg.",e3:"The ready time cannot be before 00:00.",
 e4:"The deadline is too far away.",e5:"The ready time must be before the leaving time.",e6:"That is the same as your plan now. Nothing would change.",cMic:"Speak instead of typing",cMicOn:"Listening... speak now. Tap again to stop.",cMicNone:"I did not hear anything. Tap the microphone and try again.",cMicDenied:"The microphone is blocked. Allow it in your browser settings, or type instead.",cMicNet:"Voice needs internet. Please type instead.",cMicFail:"Voice did not work. Please type instead.",e12:"A truck is already planned for your produce, so you are already in the pooling.",e13:"You are already waiting for a truck, and your FPO knows. A lower offer will not change that.",e14:"Your trader's offer ({q} a kg) is not below the usual door price (about {v} a kg), so selling at your door is fine.",e15:"I cannot see your trip right now. Please try again later.",e16:"That price looks too high for one kilo. Please check it.",pJoin:"Your trader offers {q} rupees a kilo (expected about {v}). Ask to join the pooling.",pJoin0:"Your trader offers {q} rupees a kilo. Ask to join the pooling.",fJoin:"My trader pays less: join the pooling",cQuote:"Trader's offer (rupees per kg)",qJoin:"Ask to join the pooling",pOut:"You will not sell this time",pIn:"You will sell again",dNext:"next day",
 dMany:"{n} days later",sS:"Not needed any more",cMax:"You already have several requests waiting. Cancel one first.",cDup:"You already asked for exactly this.",e7:"You are already out of this plan.",e8:"You are already in this plan.",e9:"You are not in this plan right now. Ask to join again first.",e10:"That day is before the plan starts.",e11:"I cannot work out that day right now. Please say the time without a day.",fCancel:"I will not sell this time",wT:"You are not selling this time",wB:"Your FPO has taken you out of this plan. If this is a mistake, call your FPO. If you want to sell again, ask to join again.",
 wBtn:"I want to sell again",cDay:"Day",dNone:"Day of the plan",dToday:"Today",dTom:"Tomorrow",dAfter:"Day after tomorrow",
 offlineReview:"Review your request",offlineExplain:"Check the details before saving. It will be sent when the connection returns and still needs FPO approval.",offlineConfirm:"Save request on this phone",offlineCancel:"Change details",offlineQueued:"Saved on this phone. It will be sent when the internet connection returns.",offlineDuplicate:"This request is already in your offline queue.",offlineWaiting:"Waiting for internet",offlineSyncing:"Synchronizing",offlineSynced:"Sent to your FPO",offlineConflict:"Needs FPO review",offlineFailed:"Could not synchronize",offlineStatus:"Saved offline requests",offlineRetry:"Retry",
},
te: {
 ppB:"లాట్ పాస్‌పోర్ట్ (QR)",ppT:"లాట్ పాస్‌పోర్ట్",ppN:"మండీలో ఈ QR చూపించండి. ఈ లాట్‌ను Farmroute ప్లాన్ చేసిందో లేదో, మార్పు జరగలేదో లేదో ఎవరైనా స్కాన్ చేసి చూడవచ్చు.",ppFail:"పాస్‌పోర్ట్ లోడ్ కాలేదు. ఇంటర్నెట్ ఉన్నప్పుడు మళ్లీ ప్రయత్నించండి.",
 fee:"ఆపరేటర్ రుసుము",low:"మండీ ధరలు సుమారు 10% తగ్గినా లేదా ఖర్చులు పెరిగినా, మీకు కనీసం {v} రావచ్చు.",eyeOn:"PIN చూపించు",eyeOff:"PIN దాచు",cMic:"టైప్ చేయకుండా మాట్లాడండి",cMicOn:"వింటున్నాను... ఇప్పుడు మాట్లాడండి. ఆపడానికి మళ్లీ నొక్కండి.",cMicNone:"నాకు ఏమీ వినిపించలేదు. మైక్రోఫోన్ నొక్కి మళ్లీ ప్రయత్నించండి.",cMicDenied:"మైక్రోఫోన్ బ్లాక్ అయింది. బ్రౌజర్ సెట్టింగ్స్ లో అనుమతించండి, లేదా టైప్ చేయండి.",cMicNet:"వాయిస్ కి ఇంటర్నెట్ కావాలి. దయచేసి టైప్ చేయండి.",cMicFail:"వాయిస్ పని చేయలేదు. దయచేసి టైప్ చేయండి.",pnAdd:"నా ప్లాన్ మారినప్పుడు నాకు తెలియజేయండి",pnOn:"ఈ ఫోన్‌లో నోటిఫికేషన్లు ఆన్‌లో ఉన్నాయి.",
 pnOff:"నోటిఫికేషన్లు ఆఫ్ చేయండి",pnBlock:"నోటిఫికేషన్లు బ్లాక్ అయ్యాయి. ఫోన్ సెట్టింగ్స్‌లో అనుమతించండి.",pnOk:"సరే. మీ ప్లాన్ మారినప్పుడు తెలియజేస్తాము.",pnGone:"నోటిఫికేషన్లు ఆఫ్ అయ్యాయి.",pnFail:"నోటిఫికేషన్లు ఆన్ చేయలేకపోయాము. మళ్లీ ప్రయత్నించండి.",login:"లాగిన్",id:"రైతు ID",pin:"PIN",help:"మీ FPO ఇచ్చిన రైతు ID, PIN వాడండి.",wrong:"రైతు ID లేదా PIN తప్పు.",comes:"ట్రక్కు వచ్చే సమయం",takes:"మీ {kg} కిలోల {crop}ను మండీ {m}కు తీసుకెళ్తుంది.",
 changed:"గత ప్లాన్ తర్వాత మీకు కొన్ని మార్పులు జరిగాయి.",recv:"మీకు వచ్చేది సుమారు",est:"అంచనా",listen:"అంతా వినండి",offer:"వ్యాపారి ఆఫర్ చూడండి",day:"మీ రోజు",s1:"{t} ట్రక్కు మీ పొలానికి వస్తుంది",s1b:"మీ పంటను సిద్ధంగా ఉంచండి.",s2:"మండీ {m}లో అమ్మకం",s2b:"మీరు వెళ్లాల్సిన అవసరం లేదు.",map:"మ్యాప్‌లో చూడండి",s3:"చెల్లింపు: సుమారు {v}",
 s3b:"అమ్మకం తర్వాత మీ FPO చెల్లిస్తుంది.",how:"ఇది ఎలా లెక్కించారు",upd:"{t}కు నవీకరించబడింది. ఆఫ్‌లైన్‌లో పని చేస్తుంది.",offl:"సిగ్నల్ లేదు. ఇది {t} నాటి మీ కార్డ్.",old:"ఈ కార్డ్ ఒక రోజుకు పైగా పాతది. దీనిపై ఆధారపడకండి.",maybe:"అప్పటి నుంచి ప్లాన్ మారి ఉండవచ్చు. సిగ్నల్ ఉన్నప్పుడు మళ్లీ చూడండి.",back:"వెనుకకు",howT:"మీ {v} ఎలా లెక్కించారు",exact:"ఖచ్చితమైనది",derived:"లెక్కించినది",assumed:"ఊహించినది",dExact:"మీరు లేదా మీ FPO నమోదు చేసినది.",
 dDer:"మీ సంఖ్యలు, ట్రిప్ ఆధారంగా లెక్కించినది.",dAss:"వ్యాపారి మీ ఇంటి దగ్గర ఇచ్చే ధర అంచనా. అసలు ఆఫర్ వేరుగా ఉండవచ్చు.",doorsI:"ఇంటి వద్ద అమ్మితే విలువ",share:"ట్రిప్ అదనపు లాభంలో మీ వాటా",doorT:"ఇంటి వద్దే అమ్మండి",doorK:"ట్రక్కు అవసరం లేదు",doorB:"ఇక్కడ వ్యాపారికి అమ్మడం కంటే ట్రక్కులో పంపితే ఎక్కువ రాదు.",doorP:"ఇంటి వద్ద అమ్మితే సుమారు",perkg:"అది కిలోకు సుమారు {v}. వ్యాపారి చాలా తక్కువ ఇస్తే, అమ్మే ముందు మీ FPOకు ఫోన్ చేయండి.",ntK:"మీకు ట్రక్కు ఖాళీ లేదు",ntT:"ఈసారి కాదు",ntB:"మీ {crop}కు ట్రక్కు కేటాయించలేదు. ట్రక్కు కోసం పొలం దగ్గర ఎదురు చూడకండి.",
 ntP:"ఇంటి వద్ద అమ్మితే సుమారు",askF:"తర్వాత ఏం చేయాలో మీ FPOను అడగండి.",call:"మీ FPOకు ఫోన్ చేయండి",out:"లాగ్ అవుట్",qLabel:"వ్యాపారి ఆఫర్ (కిలోకు ₹)",qHaul:"ట్రక్కు పంపండి: ఈ ఆఫర్ కంటే ఎక్కువ వస్తుంది.",qSell:"ఆఫర్ తీసుకోండి: ట్రక్కు కంటే ఇదే మంచిది.",qDoorOk:"ఇంటి వద్ద అమ్మడానికి ఈ ఆఫర్ బాగుంది.",qDoorLow:"ఇది సాధారణ ఇంటి ధర (కిలోకు సుమారు {v}) కంటే తక్కువ. అమ్మే ముందు మీ FPOకు ఫోన్ చేయండి.",ok:"సరే",refresh:"మళ్లీ చూడండి",exT:"దయచేసి మళ్లీ లాగిన్ అవ్వండి",
 exB:"మీ భద్రత కోసం యాప్ లాగ్ అవుట్ చేసింది. మీ PIN అదే.",lkT:"చాలా తప్పు PINలు",lkB:"15 నిమిషాలు ఆగి మళ్లీ ప్రయత్నించండి, లేదా కొత్త PIN కోసం మీ FPOను అడగండి.",nrT:"మీ ప్లాన్ సిద్ధంగా లేదు",nrB:"మీ FPO ఇంకా ప్లాన్‌ను పంచుకోలేదు. దయచేసి తర్వాత మళ్లీ చూడండి.",npT:"మీరు ఈ రోజు ప్లాన్‌లో లేరు",npB:"మీ పంట మీ FPO పంచుకున్న ప్లాన్‌లో లేదు. అమ్మడానికి పంట ఉంటే మీ FPOను అడగండి.",nsT:"సిగ్నల్ లేదు",nsB:"ఈ ఫోన్‌లో సేవ్ చేసిన కార్డ్ లేదు. ఇంటర్నెట్‌కు కనెక్ట్ అయి లాగిన్ అవ్వండి.",farmer:"రైతు",net:"సర్వర్‌ను చేరుకోలేకపోయాం. మళ్లీ ప్రయత్నించండి.",stop:"ఆపండి",
 newVer:"కొత్త వెర్షన్ సిద్ధంగా ఉంది. అప్‌డేట్ చేయడానికి ఇక్కడ నొక్కండి.",kgw:"కిలోలు",fmt:"రైతు ID సంఖ్య, PIN 6 అంకెలు ఉండాలి.",srv:"సర్వర్ సమస్య (కోడ్ {c}). మీ FPOను అడగండి.",dis:"సర్వర్‌లో రైతు లాగిన్ ఇంకా ప్రారంభం కాలేదు. మీ FPOను అడగండి.",inst:"యాప్ ఇన్‌స్టాల్ చేయండి",instIos:"ఇన్‌స్టాల్ చేయడానికి: Share నొక్కి, తర్వాత Add to Home Screen ఎంచుకోండి.",noVoice:"ఈ ఫోన్‌లో తెలుగు వాయిస్ లేదు. ఫోన్ Settings > భాష > Text-to-speech లో దాన్ని ఇన్‌స్టాల్ చేయండి.",phT:"SMS, WhatsAppలో అప్‌డేట్‌లు పొందండి",phB:"మీ ట్రక్కు సమయం లేదా చెల్లింపు మారినప్పుడు మేము మీకు మెసేజ్ చేస్తాం.",phL:"మొబైల్ నంబర్",phHint:"ఈ నంబర్‌ను ధృవీకరించడానికి SMSలో కోడ్ వస్తుంది.",
 phSend:"కోడ్ పంపండి",phSkip:"ఇప్పుడు వద్దు",phBad:"10 అంకెల మొబైల్ నంబర్ ఇవ్వండి.",phWait:"ఒక నిమిషం ఆగి మళ్లీ ప్రయత్నించండి.",phFail:"కోడ్ పంపలేకపోయాం. తర్వాత మళ్లీ ప్రయత్నించండి లేదా మీ FPOను అడగండి.",otT:"కోడ్ ఇవ్వండి",otB:"{n}కు 6 అంకెల కోడ్ పంపాం.",otL:"6 అంకెల కోడ్",otOk:"నిర్ధారించండి",otBad:"కోడ్ తప్పు. చూసి మళ్లీ ప్రయత్నించండి.",otOld:"కోడ్ గడువు ముగిసింది. వెనక్కి వెళ్లి కొత్త కోడ్ అడగండి.",otMany:"చాలా తప్పు కోడ్‌లు. కొత్త కోడ్ పంపండి.",
 otFmt:"కోడ్ 6 అంకెలు ఉండాలి.",otChg:"నంబర్ మార్చండి",otAgain:"కోడ్ మళ్లీ పంపండి",phOk:"సరే. అప్‌డేట్‌లు {n}కు SMS, WhatsAppలో వస్తాయి.",phOn:"SMS, WhatsApp అప్‌డేట్‌లు: {n}",phRm:"అప్‌డేట్‌లు ఆపండి",phRmQ:"ఈ నంబర్‌కు SMS, WhatsApp అప్‌డేట్‌లు ఆపాలా?",phAdd:"SMS, WhatsApp అప్‌డేట్‌లు పొందండి",phOff:"అప్‌డేట్‌లు ఆగిపోయాయి. మీ నంబర్ తొలగించాం.",chat:"మార్పు అడగండి",cTitle:"మార్పు అడగండి",cHint:"మీ FPOకి ఏం మారిందో చెప్పండి: ఎన్ని కిలోలు ఉన్నాయి, సరుకు ఎప్పుడు సిద్ధం, లేదా ఈసారి అమ్మడం లేదు. మీ వ్యాపారి తక్కువ ఇస్తుంటే, అదీ చెప్పి పూలింగ్‌లో చేరమని అడగండి.",
 cPh:"ఉదా: 100 కిలోలు తక్కువ",cSend:"పంపండి",cUnd:"నాకు అర్థమైంది ఇది. సరైనదేనా?",cYes:"అవును, నా FPOకి పంపండి",cNo:"కాదు, మార్చండి",cSent:"మీ FPOకి పంపాం. సమాధానం కింద కనిపిస్తుంది.",cForm:"బదులుగా ఫారం వాడండి",cTxt:"బదులుగా సందేశం టైప్ చేయండి",cFld:"ఏది మార్చాలి",cHow:"ఎలా",cVal:"విలువ",fQty:"పరిమాణం",
 fReady:"సిద్ధంగా ఉండే సమయం",fDead:"బయలుదేరాల్సిన సమయం",hQs:"ఇంత చేయండి (కిలోలు)",hQm:"కలపండి (కిలోలు)",hQl:"తగ్గించండి (కిలోలు)",hTs:"ఈ సమయానికి (సమయం)",hTm:"ఆలస్యం (గంటలు)",hTl:"ముందుగా (గంటలు)",cLlm:"నాకు అది అర్థం కాలేదు. దయచేసి ఫారం వాడండి.",cBusy:"దయచేసి వేచి ఉండండి...",cMax:"మీ అభ్యర్థనలు చాలా ఇప్పటికే వేచి ఉన్నాయి. ముందు కింద ఒకదాన్ని వెనక్కి తీసుకోండి.",cDup:"మీరు ఇదే ఇప్పటికే అడిగారు.",cClosed:"ఇప్పుడు మార్పులు తీసుకోవడం లేదు. దయచేసి మీ FPOకి కాల్ చేయండి.",cMany:"చాలా సందేశాలు. కొంతసేపు ఆగండి, లేదా మీ FPOకి కాల్ చేయండి.",
 cStale:"మీ వివరాలు మారాయి. దయచేసి మళ్లీ అడగండి.",cFail:"ఏదో తప్పు జరిగింది. మళ్లీ ప్రయత్నించండి.",cMine:"మీ అభ్యర్థనలు",cNone:"ఇంకా అభ్యర్థనలు లేవు.",cWd:"ఈ అభ్యర్థన రద్దు చేయండి",sP:"FPO సమాధానం కోసం వేచి ఉంది",sA:"ఆమోదించారు",sR:"కుదరదు",sW:"రద్దు చేశారు",sE:"గడువు ముగిసింది",r1:"చాలా ఆలస్యం",r2:"కుదరదు",
 r3:"వాహనాల్లో చోటు లేదు",r4:"మీ FPO చేయలేకపోయారు",e0:"ఏం మార్చాలో చెప్పండి: ఎన్ని కిలోలు, లేదా ఏ సమయం.",e1:"ఒకే విషయాన్ని రెండుసార్లు చెప్పారు. దానికి ఒకే విలువ పంపండి.",e2:"పరిమాణం 0 కంటే ఎక్కువ, గరిష్ఠంగా {m} కిలోలు ఉండాలి.",e3:"సిద్ధంగా ఉండే సమయం 00:00 కంటే ముందు ఉండకూడదు.",e4:"చివరి సమయం చాలా దూరంగా ఉంది.",e5:"సిద్ధంగా ఉండే సమయం బయలుదేరే సమయానికి ముందు ఉండాలి.",e6:"ఇది మీ ప్రస్తుత ప్లాన్ లాగే ఉంది. ఏమీ మారదు.",e12:"మీ సరుకుకు ఇప్పటికే ట్రక్కు ఏర్పాటైంది, అంటే మీరు ఇప్పటికే పూలింగ్‌లో ఉన్నారు.",e13:"మీరు ఇప్పటికే ట్రక్కు కోసం వేచి ఉన్నారు, మీ FPOకి తెలుసు. తక్కువ ఆఫర్ వల్ల అది మారదు.",e14:"మీ వ్యాపారి ఆఫర్ ({q} రూపాయలు కిలో) సాధారణ ఇంటి ధర (సుమారు {v} రూపాయలు కిలో) కంటే తక్కువ కాదు, కాబట్టి ఇంటి వద్ద అమ్మడం సరే.",e15:"ఇప్పుడు మీ ట్రిప్ చూడలేకపోతున్నాను. దయచేసి కాసేపటి తర్వాత మళ్లీ ప్రయత్నించండి.",e16:"ఒక కిలోకు ఈ ధర చాలా ఎక్కువగా అనిపిస్తోంది. దయచేసి చూసుకోండి.",pJoin:"మీ వ్యాపారి కిలోకు {q} రూపాయలు ఇస్తున్నాడు (ఆశించినది సుమారు {v}). పూలింగ్‌లో చేరమని అభ్యర్థన.",pJoin0:"మీ వ్యాపారి కిలోకు {q} రూపాయలు ఇస్తున్నాడు. పూలింగ్‌లో చేరమని అభ్యర్థన.",fJoin:"నా వ్యాపారి తక్కువ ఇస్తున్నాడు: పూలింగ్‌లో చేరతా",cQuote:"వ్యాపారి ఇచ్చే ధర (కిలోకు రూపాయలు)",qJoin:"పూలింగ్‌లో చేరమని అడగండి",pOut:"ఈసారి మీరు అమ్మడం లేదు",pIn:"మీరు మళ్లీ అమ్ముతారు",dNext:"మరుసటి రోజు",
 dMany:"{n} రోజుల తర్వాత",sS:"ఇక అవసరం లేదు",cMax:"మీకు ఇప్పటికే చాలా అభ్యర్థనలు వేచి ఉన్నాయి. ఒకటి రద్దు చేయండి.",cDup:"మీరు ఇదే ఇప్పటికే అడిగారు.",e7:"మీరు ఇప్పటికే ఈ ప్లాన్ నుండి బయట ఉన్నారు.",e8:"మీరు ఇప్పటికే ఈ ప్లాన్ లో ఉన్నారు.",e9:"మీరు ఇప్పుడు ఈ ప్లాన్ లో లేరు. ముందు మళ్లీ చేరమని అడగండి.",e10:"ఆ రోజు ప్లాన్ మొదలయ్యే ముందు ఉంది.",e11:"ఆ రోజును ఇప్పుడు లెక్కించలేను. దయచేసి రోజు లేకుండా సమయం చెప్పండి.",fCancel:"ఈసారి నేను అమ్మను",wT:"ఈసారి మీరు అమ్మడం లేదు",wB:"మీ FPO మిమ్మల్ని ఈ ప్లాన్ నుండి తీసేశారు. ఇది పొరపాటు అయితే మీ FPOకి కాల్ చేయండి. మళ్లీ అమ్మాలంటే మళ్లీ చేరమని అడగండి.",
 wBtn:"నేను మళ్లీ అమ్మాలనుకుంటున్నాను",cDay:"రోజు",dNone:"ప్లాన్ రోజు",dToday:"ఈ రోజు",dTom:"రేపు",dAfter:"ఎల్లుండి",
 offlineReview:"మీ అభ్యర్థనను పరిశీలించండి",offlineExplain:"సేవ్ చేసే ముందు వివరాలను తనిఖీ చేయండి. ఇంటర్నెట్ వచ్చినప్పుడు పంపబడుతుంది; FPO ఆమోదం ఇంకా అవసరం.",offlineConfirm:"ఈ ఫోన్‌లో అభ్యర్థనను సేవ్ చేయండి",offlineCancel:"వివరాలను మార్చండి",offlineQueued:"ఈ ఫోన్‌లో సేవ్ అయింది. ఇంటర్నెట్ వచ్చినప్పుడు పంపబడుతుంది.",offlineDuplicate:"ఈ అభ్యర్థన ఇప్పటికే ఆఫ్‌లైన్ జాబితాలో ఉంది.",offlineWaiting:"ఇంటర్నెట్ కోసం వేచి ఉంది",offlineSyncing:"సమకాలీకరిస్తోంది",offlineSynced:"మీ FPOకి పంపబడింది",offlineConflict:"FPO పరిశీలన అవసరం",offlineFailed:"పంపడం సాధ్యం కాలేదు",offlineStatus:"ఆఫ్‌లైన్‌లో సేవ్ చేసిన అభ్యర్థనలు",offlineRetry:"మళ్లీ ప్రయత్నించండి",
},
hi: {
 ppB:"लॉट पासपोर्ट (QR)",ppT:"लॉट पासपोर्ट",ppN:"मंडी में यह QR दिखाएँ। कोई भी इसे स्कैन करके जाँच सकता है कि यह लॉट Farmroute ने प्लान किया है और इसमें कोई बदलाव नहीं हुआ।",ppFail:"पासपोर्ट लोड नहीं हुआ। इंटरनेट होने पर फिर कोशिश करें।",
 fee:"ऑपरेटर शुल्क",low:"अगर मंडी भाव लगभग 10% गिरें या खर्च बढ़े, तो आपको कम से कम {v} मिल सकता है।",eyeOn:"PIN दिखाएं",eyeOff:"PIN छिपाएं",cMic:"टाइप करने की जगह बोलें",cMicOn:"सुन रहा हूँ... अब बोलें। रोकने के लिए फिर दबाएँ।",cMicNone:"मुझे कुछ सुनाई नहीं दिया। माइक्रोफ़ोन दबाकर फिर कोशिश करें।",cMicDenied:"माइक्रोफ़ोन बंद है। ब्राउज़र सेटिंग में अनुमति दें, या टाइप करें।",cMicNet:"आवाज़ के लिए इंटरनेट चाहिए। कृपया टाइप करें।",cMicFail:"आवाज़ काम नहीं की। कृपया टाइप करें।",pnAdd:"मेरा प्लान बदलने पर मुझे बताएं",pnOn:"इस फ़ोन पर नोटिफ़िकेशन चालू हैं।",
 pnOff:"नोटिफ़िकेशन बंद करें",pnBlock:"नोटिफ़िकेशन बंद हैं। फ़ोन सेटिंग में इजाज़त दें।",pnOk:"ठीक है। प्लान बदलने पर हम आपको बताएंगे।",pnGone:"नोटिफ़िकेशन बंद हो गए।",pnFail:"नोटिफ़िकेशन चालू नहीं हो सके। फिर कोशिश करें।",login:"लॉग इन",id:"किसान ID",pin:"PIN",help:"अपने FPO से मिला किसान ID और PIN डालें।",wrong:"किसान ID या PIN गलत है।",comes:"ट्रक आने का समय",takes:"यह आपके {kg} किलो {crop} को मंडी {m} ले जाएगा।",
 changed:"पिछले प्लान के बाद आपके लिए कुछ बदला है।",recv:"आपको लगभग मिलेंगे",est:"अनुमान",listen:"सब सुनें",offer:"व्यापारी का ऑफर जाँचें",day:"आपका दिन",s1:"{t} ट्रक आपके खेत पर आएगा",s1b:"अपनी उपज तैयार रखें।",s2:"मंडी {m} में बिक्री",s2b:"आपको जाने की ज़रूरत नहीं है।",map:"नक्शे पर खोलें",s3:"भुगतान: लगभग {v}",
 s3b:"बिक्री के बाद आपका FPO भुगतान करेगा।",how:"यह कैसे निकाला गया",upd:"{t} को अपडेट हुआ। ऑफ़लाइन भी चलता है।",offl:"सिग्नल नहीं है। यह {t} का आपका कार्ड है।",old:"यह कार्ड एक दिन से ज़्यादा पुराना है। इस पर भरोसा न करें।",maybe:"तब से प्लान बदल सकता है। सिग्नल आने पर फिर देखें।",back:"वापस",howT:"आपके {v} कैसे निकाले गए",exact:"सटीक",derived:"निकाला गया",assumed:"अनुमानित",dExact:"आपने या आपके FPO ने यह दर्ज किया।",
 dDer:"आपकी संख्याओं और ट्रिप से निकाला गया।",dAss:"आपके दरवाज़े पर व्यापारी के दाम का अनुमान। असली ऑफर अलग हो सकता है।",doorsI:"दरवाज़े पर बेचने का मूल्य",share:"ट्रिप के अतिरिक्त लाभ में आपका हिस्सा",doorT:"अपने दरवाज़े पर बेचें",doorK:"ट्रक की ज़रूरत नहीं",doorB:"यहाँ व्यापारी को बेचने से ट्रक भेजने पर ज़्यादा नहीं मिलेगा।",doorP:"दरवाज़े पर बेचने पर लगभग",perkg:"यह लगभग {v} प्रति किलो है। अगर व्यापारी बहुत कम दे, तो बेचने से पहले अपने FPO को फ़ोन करें।",ntK:"आपके लिए ट्रक खाली नहीं है",ntT:"इस बार नहीं",ntB:"आपके {crop} के लिए ट्रक नहीं मिला। ट्रक के इंतज़ार में खेत पर न रुकें।",
 ntP:"दरवाज़े पर बेचने पर लगभग",askF:"आगे क्या करें, अपने FPO से पूछें।",call:"अपने FPO को फ़ोन करें",out:"लॉग आउट",qLabel:"व्यापारी का ऑफर (₹ प्रति किलो)",qHaul:"ट्रक भेजें: इस ऑफर से ज़्यादा मिलेगा।",qSell:"ऑफर ले लें: यह ट्रक से बेहतर है।",qDoorOk:"दरवाज़े पर बेचने के लिए यह ऑफर ठीक है।",qDoorLow:"यह सामान्य दाम (लगभग {v} प्रति किलो) से कम है। बेचने से पहले अपने FPO को फ़ोन करें।",ok:"ठीक है",refresh:"फिर देखें",exT:"कृपया फिर से लॉग इन करें",
 exB:"आपकी सुरक्षा के लिए ऐप ने लॉग आउट कर दिया। आपका PIN वही है।",lkT:"बहुत ज़्यादा गलत PIN",lkB:"15 मिनट रुककर फिर कोशिश करें, या नए PIN के लिए अपने FPO से कहें।",nrT:"आपका प्लान तैयार नहीं है",nrB:"आपके FPO ने अभी प्लान साझा नहीं किया है। कृपया बाद में फिर देखें।",npT:"आप आज के प्लान में नहीं हैं",npB:"आपकी उपज आपके FPO के साझा प्लान में नहीं है। बेचने के लिए उपज हो तो अपने FPO से पूछें।",nsT:"सिग्नल नहीं है",nsB:"इस फ़ोन में कोई सेव किया कार्ड नहीं है। इंटरनेट से जुड़कर लॉग इन करें।",farmer:"किसान",net:"सर्वर तक नहीं पहुँच सके। फिर कोशिश करें।",stop:"रोकें",
 newVer:"नया वर्शन तैयार है। अपडेट करने के लिए यहाँ दबाएँ।",kgw:"किलो",fmt:"किसान ID संख्या और PIN 6 अंकों का होना चाहिए।",srv:"सर्वर की समस्या (कोड {c})। अपने FPO से पूछें।",dis:"सर्वर पर किसान लॉगिन अभी चालू नहीं है। अपने FPO से पूछें।",inst:"ऐप इंस्टॉल करें",instIos:"इंस्टॉल करने के लिए: Share दबाएँ, फिर Add to Home Screen चुनें।",noVoice:"इस फ़ोन में हिन्दी आवाज़ नहीं है। फ़ोन Settings > भाषा > Text-to-speech में उसे इंस्टॉल करें।",phT:"SMS और WhatsApp पर अपडेट पाएँ",phB:"ट्रक का समय या भुगतान बदलने पर हम आपको मैसेज करेंगे।",phL:"मोबाइल नंबर",phHint:"इस नंबर की जाँच के लिए SMS से कोड आएगा।",
 phSend:"कोड भेजें",phSkip:"अभी नहीं",phBad:"10 अंकों का मोबाइल नंबर डालें।",phWait:"एक मिनट रुककर फिर कोशिश करें।",phFail:"कोड नहीं भेज सके। बाद में फिर कोशिश करें या अपने FPO से पूछें।",otT:"कोड डालें",otB:"हमने {n} पर 6 अंकों का कोड भेजा है।",otL:"6 अंकों का कोड",otOk:"पक्का करें",otBad:"कोड सही नहीं है। जाँचकर फिर कोशिश करें।",otOld:"कोड की समय-सीमा खत्म हो गई। वापस जाकर नया कोड माँगें।",otMany:"बहुत ज़्यादा गलत कोड। नया कोड भेजें।",
 otFmt:"कोड 6 अंकों का होता है।",otChg:"नंबर बदलें",otAgain:"कोड फिर भेजें",phOk:"हो गया। अपडेट {n} पर SMS और WhatsApp से आएँगे।",phOn:"SMS और WhatsApp अपडेट: {n}",phRm:"अपडेट बंद करें",phRmQ:"इस नंबर पर SMS और WhatsApp अपडेट बंद करें?",phAdd:"SMS और WhatsApp अपडेट पाएँ",phOff:"अपडेट बंद हो गए। आपका नंबर हटा दिया गया।",chat:"बदलाव माँगें",cTitle:"बदलाव माँगें",cHint:"अपने FPO को बताएँ क्या बदला: कितने किलो है, माल कब तैयार है, या इस बार आप नहीं बेचेंगे। अगर आपका व्यापारी कम दे रहा है, तो बताएँ और पूलिंग में शामिल होने को कहें।",
 cPh:"जैसे: 100 किलो कम",cSend:"भेजें",cUnd:"मैंने यह समझा है। क्या यह सही है?",cYes:"हाँ, मेरे FPO को भेजें",cNo:"नहीं, बदलें",cSent:"आपके FPO को भेज दिया। जवाब नीचे दिखेगा।",cForm:"इसकी जगह फ़ॉर्म भरें",cTxt:"इसकी जगह संदेश लिखें",cFld:"क्या बदलना है",cHow:"कैसे",cVal:"मान",fQty:"मात्रा",
 fReady:"तैयार होने का समय",fDead:"निकलने का आख़िरी समय",hQs:"इतना करें (किलो)",hQm:"जोड़ें (किलो)",hQl:"घटाएँ (किलो)",hTs:"इस समय पर (समय)",hTm:"देर से (घंटे)",hTl:"जल्दी (घंटे)",cLlm:"मैं यह समझ नहीं पाया। कृपया फ़ॉर्म भरें।",cBusy:"कृपया प्रतीक्षा करें...",cMax:"आपके कई अनुरोध पहले से इंतज़ार में हैं। पहले नीचे से एक वापस लें।",cDup:"आप यही बात पहले ही माँग चुके हैं।",cClosed:"अभी बदलाव नहीं लिए जा रहे। कृपया अपने FPO को फ़ोन करें।",cMany:"बहुत ज़्यादा संदेश। थोड़ी देर रुकें, या अपने FPO को फ़ोन करें।",
 cStale:"आपकी जानकारी बदल गई है। कृपया फिर से भेजें।",cFail:"कुछ गड़बड़ हो गई। फिर कोशिश करें।",cMine:"आपके अनुरोध",cNone:"अभी कोई अनुरोध नहीं।",cWd:"यह अनुरोध रद्द करें",sP:"FPO के जवाब का इंतज़ार",sA:"मंज़ूर",sR:"नहीं हो सकता",sW:"रद्द किया",sE:"समय निकल गया",r1:"बहुत देर हो चुकी",r2:"नहीं हो सकता",
 r3:"गाड़ी में जगह नहीं",r4:"आपका FPO यह नहीं कर सका",e0:"बताएँ क्या बदलना है: कितने किलो, या कौन सा समय।",e1:"आपने एक ही चीज़ दो बार बताई। उसके लिए एक ही मान भेजें।",e2:"मात्रा 0 से ज़्यादा और अधिकतम {m} किलो होनी चाहिए।",e3:"तैयार होने का समय 00:00 से पहले नहीं हो सकता।",e4:"आख़िरी समय बहुत दूर है।",e5:"तैयार होने का समय निकलने के समय से पहले होना चाहिए।",e6:"यह आपकी मौजूदा योजना जैसा ही है। कुछ नहीं बदलेगा।",e12:"आपके माल के लिए ट्रक पहले से तय है, यानी आप पहले से पूलिंग में हैं।",e13:"आप पहले से ट्रक का इंतज़ार कर रहे हैं और आपके FPO को पता है। कम भाव से यह नहीं बदलेगा।",e14:"आपके व्यापारी का भाव ({q} रुपये किलो) सामान्य दरवाज़े के भाव (लगभग {v} रुपये किलो) से कम नहीं है, इसलिए यहीं बेचना ठीक है।",e15:"अभी मैं आपकी ट्रिप नहीं देख पा रहा हूँ। कृपया बाद में फिर कोशिश करें।",e16:"यह भाव एक किलो के लिए बहुत ज़्यादा लगता है। कृपया जाँच लें।",pJoin:"आपका व्यापारी {q} रुपये किलो दे रहा है (उम्मीद लगभग {v})। पूलिंग में शामिल होने का अनुरोध।",pJoin0:"आपका व्यापारी {q} रुपये किलो दे रहा है। पूलिंग में शामिल होने का अनुरोध।",fJoin:"मेरा व्यापारी कम दे रहा है: पूलिंग में शामिल हों",cQuote:"व्यापारी का भाव (रुपये प्रति किलो)",qJoin:"पूलिंग में शामिल होने को कहें",pOut:"इस बार आप नहीं बेचेंगे",pIn:"आप फिर से बेचेंगे",dNext:"अगले दिन",
 dMany:"{n} दिन बाद",sS:"अब ज़रूरत नहीं",cMax:"आपके कई अनुरोध पहले से इंतज़ार में हैं। एक रद्द करें।",cDup:"आप यही पहले माँग चुके हैं।",e7:"आप पहले से इस योजना से बाहर हैं।",e8:"आप पहले से इस योजना में हैं।",e9:"आप अभी इस योजना में नहीं हैं। पहले फिर से जुड़ने को कहें।",e10:"वह दिन योजना शुरू होने से पहले है।",e11:"मैं अभी वह दिन तय नहीं कर पा रहा। कृपया बिना दिन के समय बताएँ।",fCancel:"इस बार मैं नहीं बेचूँगा",wT:"इस बार आप नहीं बेच रहे",wB:"आपके FPO ने आपको इस योजना से हटा दिया है। अगर यह गलती है तो अपने FPO को फ़ोन करें। फिर से बेचना हो तो फिर से जुड़ने को कहें।",
 wBtn:"मैं फिर से बेचना चाहता हूँ",cDay:"दिन",dNone:"योजना का दिन",dToday:"आज",dTom:"कल",dAfter:"परसों",
 offlineReview:"अपना अनुरोध जाँचें",offlineExplain:"सेव करने से पहले विवरण जाँचें। इंटरनेट लौटने पर भेजा जाएगा और FPO की मंज़ूरी फिर भी ज़रूरी होगी।",offlineConfirm:"इस फ़ोन पर अनुरोध सेव करें",offlineCancel:"विवरण बदलें",offlineQueued:"इस फ़ोन पर सेव हो गया। इंटरनेट लौटने पर भेजा जाएगा।",offlineDuplicate:"यह अनुरोध पहले से ऑफ़लाइन सूची में है।",offlineWaiting:"इंटरनेट की प्रतीक्षा",offlineSyncing:"सिंक हो रहा है",offlineSynced:"आपके FPO को भेज दिया गया",offlineConflict:"FPO की समीक्षा ज़रूरी",offlineFailed:"सिंक नहीं हो सका",offlineStatus:"ऑफ़लाइन सेव किए गए अनुरोध",offlineRetry:"फिर कोशिश करें",
},
ta: {
 ppB:"லாட் பாஸ்போர்ட் (QR)",ppT:"லாட் பாஸ்போர்ட்",ppN:"மண்டியில் இந்த QR-ஐ காட்டுங்கள். இந்த லாட்டை Farmroute திட்டமிட்டதா, அதில் மாற்றம் இல்லையா என்பதை யாரும் ஸ்கேன் செய்து சரிபார்க்கலாம்.",ppFail:"பாஸ்போர்ட் ஏற்றப்படவில்லை. இணையம் இருக்கும்போது மீண்டும் முயலுங்கள்.",
 fee:"இயக்குநர் கட்டணம்",low:"மண்டி விலை சுமார் 10% குறைந்தாலோ செலவு கூடினாலோ, உங்களுக்கு குறைந்தது {v} கிடைக்கலாம்.",eyeOn:"PIN-ஐக் காட்டு",eyeOff:"PIN-ஐ மறை",cMic:"தட்டச்சு செய்யாமல் பேசுங்கள்",cMicOn:"கேட்கிறேன்... இப்போது பேசுங்கள். நிறுத்த மீண்டும் தட்டவும்.",cMicNone:"எனக்கு எதுவும் கேட்கவில்லை. மைக்ரோஃபோனைத் தட்டி மீண்டும் முயற்சிக்கவும்.",cMicDenied:"மைக்ரோஃபோன் தடுக்கப்பட்டுள்ளது. உலாவி அமைப்புகளில் அனுமதியுங்கள், அல்லது தட்டச்சு செய்யுங்கள்.",cMicNet:"குரலுக்கு இணையம் தேவை. தயவுசெய்து தட்டச்சு செய்யுங்கள்.",cMicFail:"குரல் வேலை செய்யவில்லை. தயவுசெய்து தட்டச்சு செய்யுங்கள்.",pnAdd:"என் திட்டம் மாறினால் எனக்குத் தெரிவிக்கவும்",pnOn:"இந்த ஃபோனில் அறிவிப்புகள் இயக்கத்தில் உள்ளன.",
 pnOff:"அறிவிப்புகளை நிறுத்து",pnBlock:"அறிவிப்புகள் தடுக்கப்பட்டுள்ளன. ஃபோன் அமைப்புகளில் அனுமதிக்கவும்.",pnOk:"சரி. உங்கள் திட்டம் மாறினால் தெரிவிப்போம்.",pnGone:"அறிவிப்புகள் நிறுத்தப்பட்டன.",pnFail:"அறிவிப்புகளை இயக்க முடியவில்லை. மீண்டும் முயற்சிக்கவும்.",login:"உள்நுழை",id:"விவசாயி ID",pin:"PIN",help:"உங்கள் FPO கொடுத்த விவசாயி ID மற்றும் PIN-ஐப் பயன்படுத்துங்கள்.",wrong:"விவசாயி ID அல்லது PIN தவறு.",comes:"லாரி வரும் நேரம்",takes:"இது உங்கள் {kg} கிலோ {crop}-ஐ மண்டி {m}-க்கு கொண்டு செல்லும்.",
 changed:"கடைசி திட்டத்திற்குப் பிறகு உங்களுக்கு சில மாற்றங்கள் நடந்துள்ளன.",recv:"உங்களுக்கு கிடைப்பது சுமார்",est:"மதிப்பீடு",listen:"அனைத்தையும் கேளுங்கள்",offer:"வியாபாரியின் விலையைச் சரிபாருங்கள்",day:"உங்கள் நாள்",s1:"{t} லாரி உங்கள் வயலுக்கு வரும்",s1b:"உங்கள் விளைபொருளைத் தயாராக வையுங்கள்.",s2:"மண்டி {m}-இல் விற்பனை",s2b:"நீங்கள் போக வேண்டியதில்லை.",map:"வரைபடத்தில் திறக்கவும்",s3:"பணம்: சுமார் {v}",
 s3b:"விற்பனைக்குப் பிறகு உங்கள் FPO செலுத்தும்.",how:"இது எப்படிக் கணக்கிடப்பட்டது",upd:"{t}-க்கு புதுப்பிக்கப்பட்டது. இணையம் இல்லாமலும் வேலை செய்யும்.",offl:"சிக்னல் இல்லை. இது {t} நேரத்து உங்கள் கார்டு.",old:"இந்த கார்டு ஒரு நாளுக்கு மேல் பழையது. இதை நம்ப வேண்டாம்.",maybe:"அதற்குப் பிறகு திட்டம் மாறியிருக்கலாம். சிக்னல் கிடைத்ததும் மீண்டும் பாருங்கள்.",back:"பின்செல்",howT:"உங்கள் {v} எப்படிக் கணக்கிடப்பட்டது",exact:"துல்லியமானது",derived:"கணக்கிடப்பட்டது",assumed:"அனுமானம்",dExact:"நீங்கள் அல்லது உங்கள் FPO பதிவு செய்தது.",
 dDer:"உங்கள் எண்கள் மற்றும் பயணத்தை வைத்துக் கணக்கிடப்பட்டது.",dAss:"உங்கள் வீட்டு வாசலில் வியாபாரி கொடுக்கக்கூடிய விலையின் ஊகம். உண்மையான விலை வேறுபடலாம்.",doorsI:"வீட்டில் விற்றால் மதிப்பு",share:"பயணத்தின் கூடுதல் லாபத்தில் உங்கள் பங்கு",doorT:"வீட்டிலேயே விற்கவும்",doorK:"லாரி தேவையில்லை",doorB:"லாரியில் அனுப்பினால் இங்கே வியாபாரிக்கு விற்பதை விட அதிகம் கிடைக்காது.",doorP:"வீட்டில் விற்றால் சுமார்",perkg:"இது கிலோவுக்கு சுமார் {v}. வியாபாரி மிகக் குறைவாகக் கேட்டால், விற்பதற்கு முன் உங்கள் FPO-வுக்கு அழையுங்கள்.",ntK:"உங்களுக்கு லாரி இல்லை",ntT:"இந்த முறை இல்லை",ntB:"உங்கள் {crop}-க்கு லாரி ஒதுக்கப்படவில்லை. லாரிக்காக வயலில் காத்திருக்க வேண்டாம்.",
 ntP:"வீட்டில் விற்றால் சுமார்",askF:"அடுத்து என்ன செய்வது என்று உங்கள் FPO-விடம் கேளுங்கள்.",call:"உங்கள் FPO-வுக்கு அழையுங்கள்",out:"வெளியேறு",qLabel:"வியாபாரியின் விலை (கிலோவுக்கு ₹)",qHaul:"லாரியை அனுப்புங்கள்: இந்த விலையை விட அதிகம் கிடைக்கும்.",qSell:"இந்த விலையை ஏற்கலாம்: லாரியை விட இது நல்லது.",qDoorOk:"வீட்டில் விற்க இந்த விலை சரியானது.",qDoorLow:"இது வழக்கமான வீட்டு விலையை (கிலோவுக்கு சுமார் {v}) விடக் குறைவு. விற்பதற்கு முன் உங்கள் FPO-வுக்கு அழையுங்கள்.",ok:"சரி",refresh:"மீண்டும் பார்",exT:"மீண்டும் உள்நுழையுங்கள்",
 exB:"உங்கள் பாதுகாப்புக்காக செயலி உங்களை வெளியேற்றியது. உங்கள் PIN மாறவில்லை.",lkT:"அதிகமான தவறான PIN",lkB:"15 நிமிடம் காத்திருந்து மீண்டும் முயலுங்கள், அல்லது புதிய PIN-க்கு உங்கள் FPO-விடம் கேளுங்கள்.",nrT:"உங்கள் திட்டம் தயாராகவில்லை",nrB:"உங்கள் FPO இன்னும் திட்டத்தைப் பகிரவில்லை. பிறகு மீண்டும் பாருங்கள்.",npT:"இன்றைய திட்டத்தில் நீங்கள் இல்லை",npB:"உங்கள் விளைபொருள் உங்கள் FPO பகிர்ந்த திட்டத்தில் இல்லை. விற்க விளைபொருள் இருந்தால் உங்கள் FPO-விடம் கேளுங்கள்.",nsT:"சிக்னல் இல்லை",nsB:"இந்த போனில் சேமித்த கார்டு இல்லை. இணையத்தில் இணைந்து உள்நுழையுங்கள்.",farmer:"விவசாயி",net:"சர்வரை அடைய முடியவில்லை. மீண்டும் முயலுங்கள்.",stop:"நிறுத்து",
 newVer:"புதிய பதிப்பு தயாராக உள்ளது. புதுப்பிக்க இங்கே தொடுங்கள்.",kgw:"கிலோ",fmt:"விவசாயி ID எண்ணாகவும் PIN 6 இலக்கமாகவும் இருக்க வேண்டும்.",srv:"சர்வர் பிரச்சினை (குறியீடு {c}). உங்கள் FPO-விடம் கேளுங்கள்.",dis:"சர்வரில் விவசாயி உள்நுழைவு இன்னும் இயக்கப்படவில்லை. உங்கள் FPO-விடம் கேளுங்கள்.",inst:"செயலியை நிறுவுங்கள்",instIos:"நிறுவ: Share-ஐத் தொட்டு, பின் Add to Home Screen-ஐத் தேர்ந்தெடுங்கள்.",noVoice:"இந்த போனில் தமிழ் குரல் இல்லை. போன் Settings > மொழி > Text-to-speech-இல் அதை நிறுவுங்கள்.",phT:"SMS, WhatsApp-இல் அறிவிப்புகள் பெறுங்கள்",phB:"உங்கள் லாரி நேரம் அல்லது பணம் மாறினால் நாங்கள் செய்தி அனுப்புவோம்.",phL:"கைபேசி எண்",phHint:"இந்த எண்ணைச் சரிபார்க்க SMS-இல் ஒரு குறியீடு வரும்.",
 phSend:"குறியீட்டை அனுப்பு",phSkip:"இப்போது வேண்டாம்",phBad:"10 இலக்க கைபேசி எண்ணை உள்ளிடுங்கள்.",phWait:"ஒரு நிமிடம் காத்திருந்து மீண்டும் முயலுங்கள்.",phFail:"குறியீட்டை அனுப்ப முடியவில்லை. பிறகு முயலுங்கள் அல்லது உங்கள் FPO-விடம் கேளுங்கள்.",otT:"குறியீட்டை உள்ளிடுங்கள்",otB:"{n} எண்ணுக்கு 6 இலக்க குறியீட்டை அனுப்பினோம்.",otL:"6 இலக்க குறியீடு",otOk:"உறுதி செய்",otBad:"குறியீடு தவறு. சரிபார்த்து மீண்டும் முயலுங்கள்.",otOld:"குறியீடு காலாவதியாகிவிட்டது. பின்சென்று புதிய குறியீடு கேளுங்கள்.",otMany:"அதிகமான தவறான குறியீடுகள். புதிய குறியீட்டை அனுப்புங்கள்.",
 otFmt:"குறியீடு 6 இலக்கம்.",otChg:"எண்ணை மாற்று",otAgain:"குறியீட்டை மீண்டும் அனுப்பு",phOk:"முடிந்தது. அறிவிப்புகள் {n} எண்ணுக்கு SMS, WhatsApp-இல் வரும்.",phOn:"SMS, WhatsApp அறிவிப்புகள்: {n}",phRm:"அறிவிப்புகளை நிறுத்து",phRmQ:"இந்த எண்ணுக்கு SMS, WhatsApp அறிவிப்புகளை நிறுத்தவா?",phAdd:"SMS, WhatsApp அறிவிப்புகள் பெறுங்கள்",phOff:"அறிவிப்புகள் நிறுத்தப்பட்டன. உங்கள் எண் நீக்கப்பட்டது.",chat:"மாற்றம் கேளுங்கள்",cTitle:"மாற்றம் கேளுங்கள்",cHint:"உங்கள் FPO-விடம் என்ன மாறியது என்று சொல்லுங்கள்: எத்தனை கிலோ உள்ளது, விளைபொருள் எப்போது தயார், அல்லது இந்த முறை விற்க மாட்டீர்கள். உங்கள் வியாபாரி குறைவாகக் கொடுத்தால், அதைச் சொல்லி பூலிங்கில் சேரக் கேளுங்கள்.",
 cPh:"எ.கா: 100 கிலோ குறைவு",cSend:"அனுப்பு",cUnd:"எனக்குப் புரிந்தது இது. சரியா?",cYes:"ஆம், என் FPO-விற்கு அனுப்பு",cNo:"இல்லை, மாற்று",cSent:"உங்கள் FPO-விற்கு அனுப்பப்பட்டது. பதில் கீழே தெரியும்.",cForm:"அதற்குப் பதிலாக படிவத்தைப் பயன்படுத்துங்கள்",cTxt:"அதற்குப் பதிலாக செய்தி தட்டச்சு செய்யுங்கள்",cFld:"எதை மாற்ற வேண்டும்",cHow:"எப்படி",cVal:"மதிப்பு",fQty:"அளவு",
 fReady:"தயாராகும் நேரம்",fDead:"புறப்பட வேண்டிய நேரம்",hQs:"இவ்வளவாக்கு (கிலோ)",hQm:"கூட்டு (கிலோ)",hQl:"குறை (கிலோ)",hTs:"இந்த நேரத்துக்கு (நேரம்)",hTm:"தாமதம் (மணி)",hTl:"முன்னதாக (மணி)",cLlm:"எனக்கு அது புரியவில்லை. தயவுசெய்து படிவத்தைப் பயன்படுத்துங்கள்.",cBusy:"தயவுசெய்து காத்திருங்கள்...",cMax:"உங்கள் பல கோரிக்கைகள் ஏற்கனவே காத்திருக்கின்றன. முதலில் கீழே ஒன்றைத் திரும்பப் பெறுங்கள்.",cDup:"இதையே நீங்கள் ஏற்கனவே கேட்டுவிட்டீர்கள்.",cClosed:"இப்போது மாற்றங்கள் ஏற்கப்படுவதில்லை. தயவுசெய்து உங்கள் FPO-வை அழையுங்கள்.",cMany:"நிறைய செய்திகள். சிறிது நேரம் காத்திருங்கள், அல்லது உங்கள் FPO-வை அழையுங்கள்.",
 cStale:"உங்கள் விவரங்கள் மாறிவிட்டன. தயவுசெய்து மீண்டும் கேளுங்கள்.",cFail:"ஏதோ தவறு நடந்தது. மீண்டும் முயற்சிக்கவும்.",cMine:"உங்கள் கோரிக்கைகள்",cNone:"இன்னும் கோரிக்கைகள் இல்லை.",cWd:"இந்தக் கோரிக்கையை ரத்து செய்",sP:"FPO பதிலுக்காக காத்திருக்கிறது",sA:"ஒப்புக்கொள்ளப்பட்டது",sR:"இயலாது",sW:"ரத்து செய்யப்பட்டது",sE:"காலாவதியானது",r1:"மிகவும் தாமதம்",r2:"இயலாது",
 r3:"வாகனத்தில் இடம் இல்லை",r4:"உங்கள் FPO-வால் முடியவில்லை",e0:"என்ன மாற்ற வேண்டும் என்று சொல்லுங்கள்: எத்தனை கிலோ, அல்லது எந்த நேரம்.",e1:"ஒரே விஷயத்தை இரண்டு முறை சொன்னீர்கள். அதற்கு ஒரு மதிப்பு மட்டும் அனுப்புங்கள்.",e2:"அளவு 0-க்கு மேல், அதிகபட்சம் {m} கிலோ இருக்க வேண்டும்.",e3:"தயாராகும் நேரம் 00:00-க்கு முன் இருக்க முடியாது.",e4:"கடைசி நேரம் மிகவும் தொலைவில் உள்ளது.",e5:"தயாராகும் நேரம் புறப்படும் நேரத்துக்கு முன் இருக்க வேண்டும்.",e6:"இது உங்கள் தற்போதைய திட்டத்துக்கு சமம். எதுவும் மாறாது.",e12:"உங்கள் விளைபொருளுக்கு ஏற்கனவே லாரி திட்டமிடப்பட்டுள்ளது, அதாவது நீங்கள் ஏற்கனவே பூலிங்கில் இருக்கிறீர்கள்.",e13:"நீங்கள் ஏற்கனவே லாரிக்காகக் காத்திருக்கிறீர்கள், உங்கள் FPO-வுக்குத் தெரியும். குறைந்த விலை அதை மாற்றாது.",e14:"உங்கள் வியாபாரியின் விலை ({q} ரூபாய் கிலோ) வழக்கமான வீட்டு விலையை (சுமார் {v} ரூபாய் கிலோ) விடக் குறைவு அல்ல, அதனால் வீட்டில் விற்பது சரிதான்.",e15:"இப்போது உங்கள் பயணத்தைப் பார்க்க முடியவில்லை. பிறகு மீண்டும் முயற்சி செய்யுங்கள்.",e16:"ஒரு கிலோவுக்கு இந்த விலை மிக அதிகமாகத் தெரிகிறது. சரிபாருங்கள்.",pJoin:"உங்கள் வியாபாரி கிலோவுக்கு {q} ரூபாய் தருகிறார் (எதிர்பார்த்தது சுமார் {v}). பூலிங்கில் சேரக் கோரிக்கை.",pJoin0:"உங்கள் வியாபாரி கிலோவுக்கு {q} ரூபாய் தருகிறார். பூலிங்கில் சேரக் கோரிக்கை.",fJoin:"என் வியாபாரி குறைவாகத் தருகிறார்: பூலிங்கில் சேர",cQuote:"வியாபாரி தரும் விலை (கிலோவுக்கு ரூபாய்)",qJoin:"பூலிங்கில் சேரக் கேளுங்கள்",pOut:"இந்த முறை நீங்கள் விற்க மாட்டீர்கள்",pIn:"நீங்கள் மீண்டும் விற்பீர்கள்",dNext:"அடுத்த நாள்",
 dMany:"{n} நாட்கள் கழித்து",sS:"இனி தேவையில்லை",cMax:"உங்களுக்கு ஏற்கனவே பல கோரிக்கைகள் காத்திருக்கின்றன. ஒன்றை ரத்து செய்யுங்கள்.",cDup:"இதையே நீங்கள் ஏற்கனவே கேட்டுவிட்டீர்கள்.",e7:"நீங்கள் ஏற்கனவே இந்தத் திட்டத்திலிருந்து வெளியே உள்ளீர்கள்.",e8:"நீங்கள் ஏற்கனவே இந்தத் திட்டத்தில் உள்ளீர்கள்.",e9:"நீங்கள் இப்போது இந்தத் திட்டத்தில் இல்லை. முதலில் மீண்டும் சேரச் சொல்லுங்கள்.",e10:"அந்த நாள் திட்டம் தொடங்கும் முன் உள்ளது.",e11:"அந்த நாளை இப்போது கணக்கிட முடியவில்லை. தயவுசெய்து நாள் இல்லாமல் நேரத்தைச் சொல்லுங்கள்.",fCancel:"இந்த முறை நான் விற்க மாட்டேன்",wT:"இந்த முறை நீங்கள் விற்கவில்லை",wB:"உங்கள் FPO உங்களை இந்தத் திட்டத்திலிருந்து நீக்கிவிட்டார். இது தவறு என்றால் உங்கள் FPO-வை அழையுங்கள். மீண்டும் விற்க விரும்பினால் மீண்டும் சேரச் சொல்லுங்கள்.",
 wBtn:"நான் மீண்டும் விற்க விரும்புகிறேன்",cDay:"நாள்",dNone:"திட்டத்தின் நாள்",dToday:"இன்று",dTom:"நாளை",dAfter:"நாளை மறுநாள்",
 offlineReview:"உங்கள் கோரிக்கையைச் சரிபார்க்கவும்",offlineExplain:"சேமிப்பதற்கு முன் விவரங்களைச் சரிபார்க்கவும். இணையம் திரும்பியதும் அனுப்பப்படும்; FPO ஒப்புதல் இன்னும் தேவை.",offlineConfirm:"இந்தத் தொலைபேசியில் கோரிக்கையைச் சேமிக்கவும்",offlineCancel:"விவரங்களை மாற்றவும்",offlineQueued:"இந்தத் தொலைபேசியில் சேமிக்கப்பட்டது. இணையம் திரும்பியதும் அனுப்பப்படும்.",offlineDuplicate:"இந்தக் கோரிக்கை ஏற்கனவே ஆஃப்லைன் பட்டியலில் உள்ளது.",offlineWaiting:"இணையத்திற்காக காத்திருக்கிறது",offlineSyncing:"ஒத்திசைக்கிறது",offlineSynced:"உங்கள் FPO-க்கு அனுப்பப்பட்டது",offlineConflict:"FPO மதிப்பாய்வு தேவை",offlineFailed:"ஒத்திசைக்க முடியவில்லை",offlineStatus:"ஆஃப்லைனில் சேமித்த கோரிக்கைகள்",offlineRetry:"மீண்டும் முயற்சிக்கவும்",
}};
// ---- Privacy and consent (backend consent.py). CONSENT_V must equal consent.CURRENT_VERSION; a test checks it.
const CONSENT_V = "2026-12-v1";
const CN = {
 en: { cnT:"Before you ask for a change", cnWhat:"If you type or speak a request, an AI service reads it to find out what you want to change. You always check it before it goes to your FPO.", cnNot:"We do not send your name, farmer ID, phone number or PIN to the AI.", cnVoice:"Also let me speak my request. Your phone's online speech service will hear your voice. We only get the words.", cnNoForm:"If you say no, you can still ask for changes with the form.", cnKeep:"Your last few messages are kept for 10 minutes. You can take your permission back at any time under Privacy.", cnYes:"Yes, allow", cnNo:"No, use the form", cnAsk:"Allow the AI assistant to read my messages", cnOld:"This app is out of date. Please close it and open it again.", pvL:"Privacy", pvT:"Your privacy", pvAiOn:"AI assistant: allowed", pvAiOff:"AI assistant: not allowed", pvVoOn:"Speaking: allowed", pvVoOff:"Speaking: not allowed", pvDate:"Saved on {d}", pvWd:"Take back my permission", pvAllow:"Change my choice", pvGone:"Done. Your permission is taken back and your saved messages are deleted. Your plan and payout have not changed.", asBy:"Sent for you by {n} at your FPO", alC:"Your FPO is checking the temperature on the vehicle that will carry your produce. You do not need to do anything.", alH:"Your FPO has looked at the temperature on your produce's vehicle and is taking action. You do not need to do anything." },
 te: { cnT:"మార్పు అడగడానికి ముందు", cnWhat:"మీరు మార్పు కోసం టైప్ చేసినా, చెప్పినా, మీకు ఏమి కావాలో తెలుసుకోవడానికి ఒక AI సేవ దాన్ని చదువుతుంది. మీ FPOకి వెళ్ళే ముందు మీరు ఎప్పుడూ దాన్ని సరిచూసుకుంటారు.", cnNot:"మీ పేరు, రైతు ID, ఫోన్ నంబర్, PIN ను AIకి మేము పంపము.", cnVoice:"నా అభ్యర్థనను మాట్లాడి చెప్పడానికి కూడా అనుమతించు. మీ ఫోన్ ఆన్‌లైన్ స్పీచ్ సేవ మీ గొంతు వింటుంది. మాకు పదాలు మాత్రమే వస్తాయి.", cnNoForm:"మీరు వద్దంటే, ఫారంతో మార్పులు అడగవచ్చు.", cnKeep:"మీ చివరి కొన్ని సందేశాలు 10 నిమిషాలు ఉంచబడతాయి. గోప్యత విభాగంలో ఎప్పుడైనా మీ అనుమతిని వెనక్కి తీసుకోవచ్చు.", cnYes:"అవును, అనుమతిస్తాను", cnNo:"వద్దు, ఫారం వాడతాను", cnAsk:"నా సందేశాలు చదవడానికి AI సహాయకుడిని అనుమతించు", cnOld:"ఈ యాప్ పాతది. దయచేసి మూసివేసి మళ్లీ తెరవండి.", pvL:"గోప్యత", pvT:"మీ గోప్యత", pvAiOn:"AI సహాయకుడు: అనుమతి ఉంది", pvAiOff:"AI సహాయకుడు: అనుమతి లేదు", pvVoOn:"మాట్లాడటం: అనుమతి ఉంది", pvVoOff:"మాట్లాడటం: అనుమతి లేదు", pvDate:"{d} న సేవ్ చేయబడింది", pvWd:"నా అనుమతిని వెనక్కి తీసుకో", pvAllow:"నా ఎంపిక మార్చు", pvGone:"పూర్తయింది. మీ అనుమతి వెనక్కి తీసుకోబడింది, మీ సేవ్ చేసిన సందేశాలు తొలగించబడ్డాయి. మీ ప్లాన్, చెల్లింపు మారలేదు.", asBy:"మీ FPOలోని {n} మీ తరపున పంపారు", alC:"మీ పంటను తీసుకెళ్లే వాహనంలోని ఉష్ణోగ్రతను మీ FPO పరిశీలిస్తోంది. మీరు ఏమీ చేయనవసరం లేదు.", alH:"మీ పంట ఉన్న వాహనంలోని ఉష్ణోగ్రతను మీ FPO పరిశీలించి, చర్య తీసుకుంటోంది. మీరు ఏమీ చేయనవసరం లేదు." },
 hi: { cnT:"बदलाव माँगने से पहले", cnWhat:"आप बदलाव के लिए लिखें या बोलें, तो एक AI सेवा उसे पढ़कर समझती है कि आप क्या बदलना चाहते हैं। आपके FPO को जाने से पहले आप उसे हमेशा जाँच लेते हैं।", cnNot:"हम आपका नाम, किसान ID, फ़ोन नंबर या PIN AI को नहीं भेजते।", cnVoice:"मुझे बोलकर अनुरोध करने की भी अनुमति दें। आपके फ़ोन की ऑनलाइन आवाज़ सेवा आपकी आवाज़ सुनेगी। हमें सिर्फ़ शब्द मिलते हैं।", cnNoForm:"मना करने पर भी आप फ़ॉर्म से बदलाव माँग सकते हैं।", cnKeep:"आपके पिछले कुछ संदेश 10 मिनट तक रखे जाते हैं। आप गोपनीयता में कभी भी अपनी अनुमति वापस ले सकते हैं।", cnYes:"हाँ, अनुमति है", cnNo:"नहीं, फ़ॉर्म इस्तेमाल करें", cnAsk:"AI सहायक को मेरे संदेश पढ़ने की अनुमति दें", cnOld:"यह ऐप पुराना है। कृपया इसे बंद करके फिर खोलें।", pvL:"गोपनीयता", pvT:"आपकी गोपनीयता", pvAiOn:"AI सहायक: अनुमति है", pvAiOff:"AI सहायक: अनुमति नहीं", pvVoOn:"बोलना: अनुमति है", pvVoOff:"बोलना: अनुमति नहीं", pvDate:"{d} को सहेजा गया", pvWd:"मेरी अनुमति वापस लें", pvAllow:"मेरा चुनाव बदलें", pvGone:"हो गया। आपकी अनुमति वापस ले ली गई और आपके सहेजे संदेश मिटा दिए गए। आपका प्लान और भुगतान नहीं बदला है।", asBy:"आपके FPO के {n} ने आपकी ओर से भेजा", alC:"आपकी उपज ले जाने वाले वाहन के तापमान की जाँच आपका FPO कर रहा है। आपको कुछ करने की ज़रूरत नहीं है।", alH:"आपकी उपज वाले वाहन के तापमान को आपके FPO ने देखा है और कार्रवाई कर रहा है। आपको कुछ करने की ज़रूरत नहीं है।" },
 ta: { cnT:"மாற்றம் கேட்பதற்கு முன்", cnWhat:"நீங்கள் மாற்றத்தைத் தட்டச்சு செய்தாலும் பேசினாலும், நீங்கள் என்ன மாற்ற விரும்புகிறீர்கள் என்பதை அறிய ஒரு AI சேவை அதைப் படிக்கும். உங்கள் FPO-விற்குச் செல்லும் முன் நீங்கள் எப்போதும் சரிபார்க்கலாம்.", cnNot:"உங்கள் பெயர், விவசாயி ID, தொலைபேசி எண், PIN ஆகியவற்றை AI-க்கு நாங்கள் அனுப்புவதில்லை.", cnVoice:"என் கோரிக்கையைப் பேசிச் சொல்லவும் அனுமதி. உங்கள் போனின் ஆன்லைன் பேச்சுச் சேவை உங்கள் குரலைக் கேட்கும். எங்களுக்கு வார்த்தைகள் மட்டுமே கிடைக்கும்.", cnNoForm:"வேண்டாம் என்றாலும் படிவம் மூலம் மாற்றங்களைக் கேட்கலாம்.", cnKeep:"உங்கள் கடைசி சில செய்திகள் 10 நிமிடங்கள் வைக்கப்படும். தனியுரிமை பகுதியில் எப்போது வேண்டுமானாலும் அனுமதியைத் திரும்பப் பெறலாம்.", cnYes:"ஆம், அனுமதிக்கிறேன்", cnNo:"வேண்டாம், படிவம் பயன்படுத்துகிறேன்", cnAsk:"என் செய்திகளைப் படிக்க AI உதவியாளரை அனுமதி", cnOld:"இந்த ஆப் பழையது. தயவுசெய்து மூடி மீண்டும் திறக்கவும்.", pvL:"தனியுரிமை", pvT:"உங்கள் தனியுரிமை", pvAiOn:"AI உதவியாளர்: அனுமதி உள்ளது", pvAiOff:"AI உதவியாளர்: அனுமதி இல்லை", pvVoOn:"பேசுதல்: அனுமதி உள்ளது", pvVoOff:"பேசுதல்: அனுமதி இல்லை", pvDate:"{d} அன்று சேமிக்கப்பட்டது", pvWd:"என் அனுமதியைத் திரும்பப் பெறு", pvAllow:"என் தேர்வை மாற்று", pvGone:"முடிந்தது. உங்கள் அனுமதி திரும்பப் பெறப்பட்டு, சேமித்த செய்திகள் நீக்கப்பட்டன. உங்கள் திட்டமும் பணமும் மாறவில்லை.", asBy:"உங்கள் FPO-வின் {n} உங்கள் சார்பாக அனுப்பினார்", alC:"உங்கள் விளைபொருளை ஏற்றிச் செல்லும் வாகனத்தின் வெப்பநிலையை உங்கள் FPO சரிபார்த்து வருகிறது. நீங்கள் எதுவும் செய்ய வேண்டாம்.", alH:"உங்கள் விளைபொருள் உள்ள வாகனத்தின் வெப்பநிலையை உங்கள் FPO பார்த்து நடவடிக்கை எடுத்து வருகிறது. நீங்கள் எதுவும் செய்ய வேண்டாம்." } };
for (const k in CN) Object.assign(L[k], CN[k]);
const CROP = { te:{tomato:"టమాటా",onion:"ఉల్లిపాయ",potato:"బంగాళాదుంప",cauliflower:"కాలిఫ్లవర్",mango:"మామిడి",spinach:"పాలకూర"}, hi:{tomato:"टमाटर",onion:"प्याज",potato:"आलू",cauliflower:"फूलगोभी",mango:"आम",spinach:"पालक"}, ta:{tomato:"தக்காளி",onion:"வெங்காயம்",potato:"உருளைக்கிழங்கு",cauliflower:"காலிஃபிளவர்",mango:"மாம்பழம்",spinach:"பசலைக்கீரை"} };
const SPEECH = { en:"en-IN", te:"te-IN", hi:"hi-IN", ta:"ta-IN" };
const IC = { eye:'<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>', eyeoff:'<path d="M3 3l18 18M10.6 5.1A9.7 9.7 0 0 1 12 5c6.5 0 10 7 10 7a17 17 0 0 1-3.2 4M6.5 6.6A16.6 16.6 0 0 0 2 12s3.5 7 10 7c1.7 0 3.2-.4 4.5-1M9.9 9.9a3 3 0 0 0 4.2 4.2"/>', mic:'<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>', chat:'<path d="M4 5h16v11H9l-5 4V5z"/>', stop:'<rect x="6" y="6" width="12" height="12" rx="2"/>', truck:'<path d="M3 7h11v9H3zM14 10h4l3 3v3h-7"/><circle cx="7" cy="17" r="1.6"/><circle cx="17" cy="17" r="1.6"/>', sp:'<path d="M4 9v6h4l5 4V5L8 9H4z"/><path d="M16 9a4 4 0 010 6"/>', pin:'<path d="M12 21s6-5.5 6-10a6 6 0 10-12 0c0 4.5 6 10 6 10z"/><circle cx="12" cy="11" r="2"/>', phone:'<path d="M5 4h4l2 5-2.5 1.5a11 11 0 005 5L15 13l5 2v4a2 2 0 01-2 2A16 16 0 013 6a2 2 0 012-2z"/>', off:'<path d="M2 8.8a15 15 0 0120 0M5 12.5a10 10 0 0114 0M8.5 16a5 5 0 017 0M12 19.5v.5M3 3l18 18"/>', alert:'<circle cx="12" cy="12" r="9"/><path d="M12 7v6M12 16.5v.5"/>', lock:'<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 018 0v3"/>', clock:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>', user:'<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0116 0"/>' };
const S = { lang: L[localStorage.lang] ? localStorage.lang : "en", token: localStorage.token || "", card: JSON.parse(localStorage.card || "null"), at: +localStorage.cardAt || 0, view: "boot", msg: "", err: "", online: true };
const esc = x => String(x).replace(/[&<>"]/g, c => ({ "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;" }[c]));
const t = (k, v = {}) => (L[S.lang][k] || L.en[k]).replace(/\{(\w+)\}/g, (_, n) => v[n] ?? "");
const ic = n => `<svg aria-hidden="true" viewBox="0 0 24 24">${IC[n]}</svg>`;
const rs = v => "₹" + Math.round(v).toLocaleString("en-IN");
const t12 = e => { const m = /^(\d{1,2}):(\d{2})$/.exec(e || ""); if (!m) return { t: String(e || ""), p: "", h: 0, m: 0 }; const h = +m[1] % 24; return { t: `${h % 12 || 12}:${m[2]}`, p: h < 12 ? "AM" : "PM", h: h % 12 || 12, m: +m[2], h24: h, d: Math.floor(+m[1] / 24) }; };   // plan time "13:05" -> 1:05 PM
const dayTxt = d => d > 0 ? t(d === 1 ? "dNext" : "dMany", { n: d }) : "";   // a plan time past 24:00 is on a later day
const tshow = e => { const x = t12(e), s = x.p ? `${x.t} ${x.p}` : x.t; return x.d ? `${s} (${dayTxt(x.d)})` : s; };
const crop = c => (CROP[S.lang] || {})[c] || c;
const clock = ms => new Date(ms).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
const phone = () => (S.card && S.card.fpo_phone) || localStorage.fpoPhone || "";
const langBar = () => `<div class="lang">${[["en","English"],["te","తెలుగు"],["hi","हिन्दी"],["ta","தமிழ்"]].map(([k,n]) => `<button data-lang="${k}" class="${S.lang===k?"on":""}">${n}</button>`).join("")}</div>`;
const btn = (act, label, cls, icon) => `<button class="btn ${cls}" data-act="${act}">${icon ? ic(icon) : ""}${label}</button>`;
const callBtn = () => phone() ? `<a class="btn amber" href="tel:${esc(phone())}">${ic("phone")}${t("call")}</a>` : "";
let deferred = null;   // Chrome's install prompt, kept so our own button can show it
const standalone = () => matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
const instUI = () => standalone() ? "" : deferred ? btn("install", t("inst"), "line") : /iphone|ipad|ipod/i.test(navigator.userAgent) ? `<div class="note">${t("instIos")}</div>` : "";
const typing = () => ["#fid", "#pin", "#q", "#ph", "#otp", "#cq", "#cv"].some(s => $(s) && $(s).value);
addEventListener("beforeinstallprompt", e => { e.preventDefault(); deferred = e; if (S.view !== "boot" && !typing()) render(); });
addEventListener("appinstalled", () => { deferred = null; if (S.view !== "boot" && !typing()) render(); });
let spk = false;   // true while the phone is reading aloud
const lis = cls => btn("listen", t(spk ? "stop" : "listen"), cls, spk ? "stop" : "sp");
function setSpk(v) { spk = v; document.querySelectorAll("[data-act=listen]").forEach(b => { b.innerHTML = ic(v ? "stop" : "sp") + t(v ? "stop" : "listen"); }); }
function hush() { if (window.speechSynthesis) speechSynthesis.cancel(); setSpk(false); }
const upd = () => `<span class="note">${t("upd", { t: clock(S.at) })}</span>`;

const phoneRow = c => !S.online || !c.phone ? "" : c.phone.registered ? `<span class="note">${t("phOn", { n: esc(c.phone.masked || "") })}</span><button class="link" data-act="phRm" style="font-weight:400">${t("phRm")}</button>` : `<button class="link" data-act="phAdd" style="font-weight:400">${t("phAdd")}</button>`;
const skipKey = () => "phoneSkip" + (S.card ? S.card.farmer_id : "");   // "Not now" is remembered per farmer for 3 days
const wantPhone = () => S.online && S.card && S.card.phone && !S.card.phone.registered && Date.now() - (+localStorage[skipKey()] || 0) > 3 * 864e5;
// ---- Web Push: phone notifications when the plan changes for this farmer (backend push.py) ----
const pushOK = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
const b64u = k => Uint8Array.from(atob((k + "=".repeat((4 - k.length % 4) % 4)).replace(/-/g, "+").replace(/_/g, "/")), c => c.charCodeAt(0));
const pushRow = () => !S.online || !pushOK || !S.push || !S.push.key ? "" : S.push.on ? `<span class="note">${t("pnOn")}</span><button class="link" data-act="pnOff" style="font-weight:400">${t("pnOff")}</button>` : Notification.permission === "denied" ? `<span class="note">${t("pnBlock")}</span>` : `<button class="link" data-act="pnAdd" style="font-weight:400">${t("pnAdd")}</button>`;
const authed = (p, o = {}) => fetch(API + p, { ...o, headers: { "Content-Type": "application/json", Authorization: "Bearer " + S.token } });

function views() {
  const c = S.card;
  if (S.view === "chat") return chatView();
  if (S.view === "consent") return consentView();
  if (S.view === "privacy") return privacyView();
  if (S.view === "passport") return passportView();
  if (S.view === "login") return `<div class="body"><div class="row"><span class="note">Farmroute</span>${langBar()}</div><h1 class="mid" style="margin:18px 0 0">${t("login")}</h1><span class="note" style="font-size:17px">${t("help")}</span>
   <label>${t("id")}<input id="fid" name="farmer-id" inputmode="numeric" autocomplete="off" value="${esc(localStorage.fid || "")}"></label><div class="col" style="gap:6px"><label for="pin">${t("pin")}</label><div style="position:relative"><input id="pin" name="farmer-pin" inputmode="numeric" maxlength="6" type="password" autocomplete="new-password" style="padding-right:64px"><button type="button" class="eye" data-act="pinEye" aria-label="${esc(t("eyeOn"))}" aria-pressed="false">${ic("eye")}</button></div></div>
   ${S.err ? `<div class="err" role="alert">${esc(S.err)}</div>` : ""}<div class="col" style="margin-top:auto;gap:12px">${instUI()}${btn("login", t("login"), "green")}</div></div>`;
  if (S.view === "msg") { const [i, k] = S.msg.split(":"); return `<div class="body"><div class="row"><span class="note">Farmroute</span>${langBar()}</div><div class="ico">${ic(i)}</div><h1 class="mid" style="font-size:32px;margin-top:10px">${t(k+"T")}</h1><p style="font-size:19px;margin:0">${t(k+"B")}</p>
   <div class="col" style="margin-top:auto">${k==="lk"?callBtn()+btn("login0", t("ok"), "line"):k==="nr"?btn("refresh", t("refresh"), "amber"):k==="np"?callBtn():btn("login0", t("login"), "amber")}</div></div>`; }
  if (S.view === "slip") { const ln = k => (c.payout.lines.find(l => l.key === k) || {}).value;
   return `<div class="body"><div class="row"><button class="link" data-act="home">‹ ${t("back")}</button>${langBar()}</div><h1 class="mid" style="font-size:30px">${t("howT", { v: rs(c.payout.total_inr) })}</h1>
   <section class="slip"><div class="row"><span>${esc(crop(c.crop))}<br><span class="note">${c.qty_kg} kg</span></span><span class="tag" style="color:#1E4D3A">${t("exact")}</span></div>
   <div class="row"><span>${t("doorsI")}<br><b>${rs(ln("doorstep_value"))}</b></span><span class="tag" style="color:#8A5A00">${t("assumed")}</span></div>
   ${ln("trip_share") != null ? `<div class="row"><span>${t("share")}<br><b>+ ${rs(ln("trip_share"))}</b></span><span class="tag" style="color:#1F5F8B">${t("derived")}</span></div>` : ""}
   ${ln("operator_fee") ? `<div class="row"><span>${t("fee")}<br><b>- ${rs(-ln("operator_fee"))}</b></span><span class="tag" style="color:#1F5F8B">${t("exact")}</span></div>` : ""}
   <div style="padding-top:12px" class="note">${t("recv")}<div class="mid" style="color:#1E4D3A">${rs(c.payout.total_inr)}</div></div>
   ${c.payout.range_inr && c.payout.range_inr.low < c.payout.total_inr - 1 ? `<div class="note" style="padding-top:8px">${t("low", { v: rs(c.payout.range_inr.low) })}</div>` : ""}</section>
   <dl class="col" style="margin:0;gap:12px"><div><dt><b>${t("exact")}</b></dt><dd style="margin:0">${t("dExact")}</dd></div><div><dt><b>${t("derived")}</b></dt><dd style="margin:0">${t("dDer")}</dd></div><div><dt><b>${t("assumed")}</b></dt><dd style="margin:0">${t("dAss")}</dd></div></dl>
   <div style="margin-top:auto">${lis("amber")}</div></div>`; }
  if (S.view === "quote") return `<div class="body"><div class="row"><button class="link" data-act="home">‹ ${t("back")}</button>${langBar()}</div><h1 class="mid" style="font-size:30px">${t("offer")}</h1>
   <label>${t("qLabel")}<input id="q" inputmode="decimal" autofocus></label><div id="verdict" class="ban" aria-live="polite" style="min-height:64px;font-size:18px;font-weight:600"></div>${S.card.status === "farmgate" && S.token && S.online ? `<div id="qjoin" hidden>${btn("qJoin", t("qJoin"), "green")}</div>` : ""}</div>`;
  if (S.view === "phone" || S.view === "otp") { const ph = S.view === "phone", err = S.err ? `<div class="err" role="alert">${esc(S.err)}</div>` : "";
   return `<div class="body"><div class="row"><span class="note">Farmroute</span>${langBar()}</div><div class="ico" style="margin-top:12px">${ic("phone")}</div><h1 class="mid" style="font-size:32px;margin:6px 0 0">${t(ph ? "phT" : "otT")}</h1><span class="note" style="font-size:17px">${ph ? t("phB") : t("otB", { n: esc(S.masked || "") })}</span>
   ${ph ? `<label>${t("phL")}<input id="ph" type="tel" inputmode="tel" autocomplete="tel" placeholder="98765 43210" style="letter-spacing:.05em" value="${esc(S.ph || "")}"></label><span class="note">${t("phHint")}</span>`
        : `<label>${t("otL")}<input id="otp" inputmode="numeric" maxlength="6" autocomplete="one-time-code" placeholder="••••••"></label>${S.demo ? `<div class="note" role="status">Demo mode, no SMS sent. Code: <strong>${esc(S.demo)}</strong></div>` : ""}`}
   ${err}<div class="col" style="margin-top:auto;gap:12px">${ph ? btn("phSend", t("phSend"), "green") + btn("phSkip", t("phSkip"), "line") : btn("phVerify", t("otOk"), "green") + btn("phSend", t("otAgain"), "line") + btn("phChg", t("otChg"), "line")}</div></div>`; }
  if (c.status === "withdrawn") return withdrawnView(c);
  // card
  const st = c.status, tr = c.trip, hd = st === "hauled" ? "" : st === "unserved" ? " warn" : "";
  const kicker = st === "hauled" ? [ "truck", t("comes") ] : st === "farmgate" ? [ "pin", t("doorK") ] : [ "alert", t("ntK") ];
  const big = st === "hauled" ? `<b class="big">${t12(tr.pickup_eta).t}<small>${t12(tr.pickup_eta).p}</small></b>${t12(tr.pickup_eta).d ? `<span style="display:block;font-size:26px;font-weight:600;margin-top:2px">${esc(dayTxt(t12(tr.pickup_eta).d))}</span>` : ""}` : `<b class="mid">${st === "farmgate" ? t("doorT") : t("ntT")}</b>`;
  const sub = st === "hauled" ? t("takes", { kg: Math.round(c.qty_kg * 10) / 10, crop: crop(c.crop), m: (tr.mandis[0] || {}).id }) : st === "farmgate" ? t("doorB") : t("ntB", { crop: crop(c.crop) });
  const age = (Date.now() - S.at) / 36e5;
  const offBar = S.online ? "" : `<div class="off" role="status">${ic("off")}<span>${age > STALE_H ? t("old") : t("offl", { t: clock(S.at) })}</span></div>`;
  const door = c.doorstep_per_kg, total = rs(c.payout.total_inr);
  const money = st === "hauled" ? `<div><span class="note" style="font-size:16px">${t("recv")}</span><div class="mid">${total} <span class="tag" style="color:#8A5A00;vertical-align:middle;font-size:12px">${t("est")}</span></div></div>`
    : `<div><span class="note" style="font-size:16px">${st === "farmgate" ? t("doorP") : t("ntP")}</span><div class="mid">${total} <span class="tag" style="color:#8A5A00;vertical-align:middle;font-size:12px">${t("assumed")}</span></div></div>`;
  const day = st !== "hauled" ? "" : `<div class="side" style="padding:8px 20px 0;border-top:1px solid #D5DED8"><h2 style="font-size:24px;margin:18px 0 16px">${t("day")}</h2>
   <div class="step"><div class="sc"><span class="dot f">${ic("truck")}</span><span class="ln"></span></div><div style="padding-bottom:26px"><b style="font-size:20px">${t("s1", { t: esc(tshow(tr.pickup_eta)) })}</b><div class="note" style="font-size:16px">${t("s1b")}</div></div></div>
   <div class="step"><div class="sc"><span class="dot">${ic("pin")}</span><span class="ln"></span></div><div style="padding-bottom:26px"><b style="font-size:20px">${t("s2", { m: (tr.mandis[0] || {}).id })}</b><div class="note" style="font-size:16px">${t("s2b")}</div>${tr.mandis[0] ? `<a class="link" target="_blank" rel="noopener" href="https://www.google.com/maps/search/?api=1&query=${tr.mandis[0].lat},${tr.mandis[0].lng}">${t("map")}</a>` : ""}</div></div>
   <div class="step"><span class="dot">₹</span><div><b style="font-size:20px">${t("s3", { v: total })}</b><div class="note" style="font-size:16px">${t("s3b")}</div></div></div></div>`;
  return `${offBar}<div class="card ${st === "hauled" ? "two" : "one"}"><div class="main"><div class="hd${hd}"><div class="row"><span style="font-size:15px">${t("farmer")} ${c.farmer_id}</span>${langBar()}</div><span style="margin-top:14px;display:flex;gap:8px;align-items:center;font-size:18px">${ic(kicker[0])}${kicker[1]}</span>${big}<span style="font-size:18px">${sub}</span></div>
   <div class="body" style="flex:none">${c.changed && c.changed.length ? `<div class="ban"><b>${t("changed")}</b></div>` : ""}${c.alert ? `<div class="ban" role="status"><b>${t(c.alert.state === "handled" ? "alH" : "alC")}</b></div>` : ""}${money}
   ${st === "farmgate" ? `<div class="note" style="font-size:16px">${t("perkg", { v: rs(door) })}</div>` : ""}${st === "unserved" ? `<div class="note" style="font-size:16px">${t("askF")}</div>${callBtn()}` : ""}
   ${st === "hauled" ? lis("amber") : btn("quote", t("offer"), "amber") + lis("line")}${st === "hauled" ? btn("quote", t("offer"), "line") : ""}</div></div>${day}
   <div class="foot" style="padding:0 20px calc(24px + env(safe-area-inset-bottom));display:flex;flex-direction:column;gap:6px;margin-top:auto;padding-top:26px">${st === "hauled" ? `<button class="link" data-act="passport" style="justify-content:space-between;border-top:1px solid #D5DED8;width:100%;min-height:52px;font-size:17px;color:#14231B;font-weight:400">${t("ppB")} <span aria-hidden="true">›</span></button>` : ""}<button class="link" data-act="slip" style="justify-content:space-between;border-top:1px solid #D5DED8;width:100%;min-height:52px;font-size:17px;color:#14231B;font-weight:400">${t("how")} <span aria-hidden="true">›</span></button>${phoneRow(c)}${pushRow()}${instUI()}${upd()}<button class="link" data-act="pvOpen" style="font-weight:400">${t("pvL")}</button><button class="link" data-act="logout" style="font-weight:400">${t("out")}</button></div></div>`;
}
// ---- lot passport: a signed QR for this farmer's lot (backend: GET /farmer/me/passport, public check at /passport/verify)
function passportView() {
  const p = S.pp;
  const body = p ? `<div style="display:flex;justify-content:center;margin:14px 0">${window.farmrouteQR ? window.farmrouteQR(API + p.verify_path, 280) : ""}</div><div class="row"><span>${esc(crop(p.lot.crop))}<br><span class="note">${p.lot.kg} kg</span></span><span class="tag">${esc(p.lot_id)}</span></div><p class="note" style="font-size:16px">${t("ppN")}</p>`
    : `<div class="err" role="alert">${esc(S.ppErr || t("ppFail"))}</div>`;
  return `<div class="body"><div class="row"><button class="link" data-act="home">‹ ${t("back")}</button>${langBar()}</div><h1 class="mid" style="font-size:30px">${t("ppT")}</h1>${body}</div>`;
}
async function ppOpen() {
  hush(); S.pp = null; S.ppErr = "";
  try { const r = await fetch(API + "/farmer/me/passport", { headers: { Authorization: "Bearer " + S.token } }); if (!r.ok) throw new Error(r.status); S.pp = await r.json(); }
  catch (e) { S.ppErr = t("ppFail"); }
  S.view = "passport"; render();
}
function render() { $("#app").className = S.view === "card" && S.card && S.card.status === "hauled" ? "wide" : ""; $("#app").innerHTML = views(); document.documentElement.lang = S.lang; if (S.view === "quote") $("#q").addEventListener("input", verdict); fab(); chatFocus(); }
function verdict() {
  const q = parseFloat($("#q").value), c = S.card, el = $("#verdict"), j = $("#qjoin"); if (j) j.hidden = !(q > 0 && q < c.doorstep_per_kg);
  if (!(q > 0)) { el.textContent = ""; return; }
  el.textContent = c.status === "hauled" ? (q < c.break_even_per_kg ? t("qHaul") : t("qSell")) : (q >= c.doorstep_per_kg ? t("qDoorOk") : t("qDoorLow", { v: rs(c.doorstep_per_kg) }));
}
const vlang = x => (x.lang || "").replace("_", "-").toLowerCase();
const voices = () => new Promise(res => {   // Chrome loads voices late: getVoices() is empty on first call
  const ss = speechSynthesis, v = ss.getVoices(); if (v.length) return res(v);
  const f = () => { ss.removeEventListener("voiceschanged", f); res(ss.getVoices()); };
  ss.addEventListener("voiceschanged", f); setTimeout(f, 1500);
});
function toast(m) { const el = $("#sp"); el.textContent = m; el.hidden = false; clearTimeout(toast.h); toast.reload = false; toast.h = setTimeout(() => { if (!toast.reload) el.hidden = true; }, 10000); }
// Spoken scripts: written to sound like a person talking, not the on-screen labels read out. One idea per sentence.
const SAY = {
 en:{ pd:["", "", "", ""], t0:"{h} {ap}", t1:"{h}:{mm} {ap}", up:"Please note, something has changed for you since the last plan.",
  hauled:"Good news. A truck will come to your farm at {t}. It will take your {kg} kilos of {crop} to Mandi {m}. You do not need to go anywhere. After the sale, your FPO will pay you about {v} rupees. That is an estimate, not a promise.",
  farmgate:"You do not need a truck this time. Selling to a trader at your door pays about as much as sending it by truck. You should get about {v} rupees, that is about {p} rupees a kilo. If a trader offers much less, call your FPO before you sell.",
  unserved:"Sorry, no truck is free for your {crop} this time. Please do not wait at your farm for one. If you sell to a trader at your door, you may get about {v} rupees. Ask your FPO what to do next.",
  slip:"Here is how your {v} rupees is worked out. You have {kg} kilos of {crop}. You or your FPO entered that number. If you sold at your door, a trader would pay about {d} rupees. That is only a guess, a real offer can differ. {share}In total, you receive about {v} rupees.",
  share:"Sending it by truck adds a share of about {s} rupees from the trip. " },
 te:{ pd:["ఉదయం","మధ్యాహ్నం","సాయంత్రం","రాత్రి"], t0:"{pd} {h} గంటలకు", t1:"{pd} {h} గంటల {m} నిమిషాలకు", up:"గమనించండి, గత ప్లాన్ తర్వాత మీకు కొన్ని మార్పులు జరిగాయి.",
  hauled:"శుభవార్త. {t} ట్రక్కు మీ పొలానికి వస్తుంది. అది మీ {kg} కిలోల {crop}ను మండీ {m}కు తీసుకెళ్తుంది. మీరు ఎక్కడికీ వెళ్లాల్సిన అవసరం లేదు. అమ్మకం తర్వాత, మీ FPO మీకు సుమారు {v} రూపాయలు చెల్లిస్తుంది. ఇది అంచనా మాత్రమే, హామీ కాదు.",
  farmgate:"ఈసారి మీకు ట్రక్కు అవసరం లేదు. ట్రక్కులో పంపినా, ఇంటి వద్ద వ్యాపారికి అమ్మినా దాదాపు ఒకటే వస్తుంది. ఇంటి వద్ద అమ్మితే మీకు సుమారు {v} రూపాయలు వస్తాయి, అంటే కిలోకు సుమారు {p} రూపాయలు. వ్యాపారి చాలా తక్కువ ఇస్తే, అమ్మే ముందు మీ FPOకు ఫోన్ చేయండి.",
  unserved:"క్షమించండి, ఈసారి మీ {crop}కు ట్రక్కు ఖాళీ లేదు. ట్రక్కు కోసం పొలం దగ్గర ఎదురు చూడకండి. ఇంటి వద్ద వ్యాపారికి అమ్మితే మీకు సుమారు {v} రూపాయలు రావచ్చు. తర్వాత ఏం చేయాలో మీ FPOను అడగండి.",
  slip:"మీ {v} రూపాయలు ఎలా లెక్కించారో చెబుతాను. మీకు {kg} కిలోల {crop} ఉంది. ఈ సంఖ్యను మీరు లేదా మీ FPO నమోదు చేశారు. ఇంటి వద్ద అమ్మితే వ్యాపారి సుమారు {d} రూపాయలు ఇస్తాడు. ఇది ఊహ మాత్రమే, అసలు ఆఫర్ వేరుగా ఉండవచ్చు. {share}మొత్తం మీకు సుమారు {v} రూపాయలు వస్తాయి.",
  share:"ట్రక్కులో పంపడం వల్ల ట్రిప్ నుంచి అదనంగా సుమారు {s} రూపాయల వాటా వస్తుంది. " },
 hi:{ pd:["सुबह","दोपहर","शाम","रात"], t0:"{pd} {h} बजे", t1:"{pd} {h} बजकर {m} मिनट पर", up:"ध्यान दें, पिछले प्लान के बाद आपके लिए कुछ बदला है।",
  hauled:"अच्छी खबर। {t} आपके खेत पर ट्रक आएगा। वह आपके {kg} किलो {crop} को मंडी {m} ले जाएगा। आपको कहीं जाने की ज़रूरत नहीं है। बिक्री के बाद, आपका FPO आपको लगभग {v} रुपये देगा। यह सिर्फ़ अनुमान है, पक्का वादा नहीं।",
  farmgate:"इस बार आपको ट्रक की ज़रूरत नहीं है। ट्रक से भेजने पर भी लगभग उतना ही मिलेगा जितना यहाँ व्यापारी को बेचने पर। दरवाज़े पर बेचने से आपको लगभग {v} रुपये मिलेंगे, यानी लगभग {p} रुपये किलो। अगर व्यापारी बहुत कम दे, तो बेचने से पहले अपने FPO को फ़ोन करें।",
  unserved:"माफ़ कीजिए, इस बार आपके {crop} के लिए कोई ट्रक खाली नहीं है। ट्रक के इंतज़ार में खेत पर न रुकें। दरवाज़े पर व्यापारी को बेचने पर आपको लगभग {v} रुपये मिल सकते हैं। आगे क्या करना है, अपने FPO से पूछें।",
  slip:"आपके {v} रुपये कैसे निकाले गए, सुनिए। आपके पास {kg} किलो {crop} है। यह संख्या आपने या आपके FPO ने दर्ज की है। दरवाज़े पर बेचने पर व्यापारी लगभग {d} रुपये देगा। यह सिर्फ़ अनुमान है, असली ऑफर अलग हो सकता है। {share}कुल मिलाकर आपको लगभग {v} रुपये मिलेंगे।",
  share:"ट्रक से भेजने पर ट्रिप से लगभग {s} रुपये का अतिरिक्त हिस्सा मिलता है। " },
 ta:{ pd:["காலை","மதியம்","மாலை","இரவு"], t0:"{pd} {h} மணிக்கு", t1:"{pd} {h} மணி {m} நிமிடத்திற்கு", up:"கவனியுங்கள், கடைசி திட்டத்திற்குப் பிறகு உங்களுக்கு சில மாற்றங்கள் நடந்துள்ளன.",
  hauled:"நல்ல செய்தி. {t} லாரி உங்கள் வயலுக்கு வரும். அது உங்கள் {kg} கிலோ {crop}-ஐ மண்டி {m}-க்கு கொண்டு செல்லும். நீங்கள் எங்கும் போக வேண்டியதில்லை. விற்பனைக்குப் பிறகு, உங்கள் FPO உங்களுக்கு சுமார் {v} ரூபாய் கொடுக்கும். இது ஒரு மதிப்பீடு மட்டுமே, உறுதியான தொகை அல்ல.",
  farmgate:"இந்த முறை உங்களுக்கு லாரி தேவையில்லை. லாரியில் அனுப்பினாலும், இங்கே வியாபாரிக்கு விற்றாலும் கிட்டத்தட்ட ஒரே தொகைதான் கிடைக்கும். வீட்டில் விற்றால் உங்களுக்கு சுமார் {v} ரூபாய் கிடைக்கும், அதாவது கிலோவுக்கு சுமார் {p} ரூபாய். வியாபாரி மிகக் குறைவாகக் கேட்டால், விற்பதற்கு முன் உங்கள் FPO-வுக்கு அழையுங்கள்.",
  unserved:"மன்னிக்கவும், இந்த முறை உங்கள் {crop}-க்கு லாரி இல்லை. லாரிக்காக வயலில் காத்திருக்க வேண்டாம். வீட்டில் வியாபாரிக்கு விற்றால் உங்களுக்கு சுமார் {v} ரூபாய் கிடைக்கலாம். அடுத்து என்ன செய்வது என்று உங்கள் FPO-விடம் கேளுங்கள்.",
  slip:"உங்கள் {v} ரூபாய் எப்படிக் கணக்கிடப்பட்டது என்று சொல்கிறேன். உங்களிடம் {kg} கிலோ {crop} உள்ளது. இந்த எண்ணை நீங்கள் அல்லது உங்கள் FPO பதிவு செய்தீர்கள். வீட்டில் விற்றால் வியாபாரி சுமார் {d} ரூபாய் கொடுப்பார். இது ஒரு ஊகம் மட்டுமே, உண்மையான விலை வேறுபடலாம். {share}மொத்தத்தில் உங்களுக்கு சுமார் {v} ரூபாய் கிடைக்கும்.",
  share:"லாரியில் அனுப்புவதால் பயணத்தில் இருந்து கூடுதலாக சுமார் {s} ரூபாய் பங்கு கிடைக்கும். " } };
const fill = (str, v) => str.replace(/\{(\w+)\}/g, (_, n) => v[n] ?? "");
const about = n => { n = Math.round(n); return (n >= 1000 ? Math.round(n / 10) * 10 : n >= 100 ? Math.round(n / 5) * 5 : n).toLocaleString("en-IN"); };   // "about 4,200", not "4,201"
function lines() {   // what to read for the screen the farmer is on
  const c = S.card, tr = c.trip || {}, X = SAY[S.lang] || SAY.en, m = (tr.mandis && tr.mandis[0] || {}).id;
  const tm = t12(tr.pickup_eta), h24 = tm.h24 || 0, pd = X.pd[h24 < 4 || h24 >= 20 ? 3 : h24 < 12 ? 0 : h24 < 16 ? 1 : 2];   // morning / afternoon / evening / night
  const when = !tm.p ? tm.t : fill(tm.m ? X.t1 : X.t0, { h: tm.h, m: tm.m, mm: String(tm.m).padStart(2, "0"), ap: tm.p, pd });
  const ln = k => (c.payout.lines.find(l => l.key === k) || {}).value, sh = ln("trip_share");
  const v = { t: when, kg: c.qty_kg, crop: crop(c.crop), m, v: about(c.payout.total_inr), p: Math.round(c.doorstep_per_kg || 0).toLocaleString("en-IN"),
    d: about(ln("doorstep_value") || 0), s: sh != null ? about(sh) : "", share: sh != null ? fill(X.share, { s: about(sh) }) : "" };
  const text = S.view === "slip" ? X.slip : X[c.status] || X.unserved;
  const intro = S.view !== "slip" && c.changed && c.changed.length ? X.up + " " : "";
  return (intro + fill(text, v)).replace(/([.।!?])\s+/g, "$1\u0001").split("\u0001");   // one utterance per sentence = natural pauses
}
async function speak() {
  if (spk) return hush();   // pressed again while reading: stop
  if (!("speechSynthesis" in window)) return toast(t("noVoice"));
  const lang = S.lang, code = SPEECH[lang], base = code.split("-")[0], view = S.view;
  const parts = lines().map(x => String(x == null ? "" : x).replace(/-(?=[\u0B80-\u0BFF])/g, "")).filter(Boolean);   // Tamil case-suffix hyphen is not spoken
  setSpk(true);
  const vs = await voices(), score = x => (vlang(x) === code.toLowerCase() ? 4 : 0) + (/network|online|neural|natural|enhanced|premium|wavenet/i.test(x.name + x.voiceURI) ? 2 : 0) - (/compact|espeak/i.test(x.name + x.voiceURI) ? 3 : 0),
    v = vs.filter(x => vlang(x).split("-")[0] === base).sort((a, b) => score(b) - score(a))[0];   // best-sounding voice for the language, not just the first
  if (!spk) return;   // stopped while voices were loading
  if (!v && vs.length && lang !== "en") { setSpk(false); return toast(t("noVoice")); }   // never read Telugu/Tamil/Hindi with an English voice
  const ss = speechSynthesis, busy = ss.speaking || ss.pending; ss.cancel(); speak.keep = [];   // keep refs: Chrome drops utterances that get garbage-collected
  setTimeout(() => {   // Android Chrome ignores speak() straight after cancel()
    if (!spk) return;
    let started = false;
    parts.forEach((p, i) => { const u = new SpeechSynthesisUtterance(p); u.lang = v ? v.lang : code; if (v) u.voice = v; u.rate = .92; u.pitch = 1;
      u.onstart = () => { started = true; };
      u.onend = () => { if (i === parts.length - 1) setSpk(false); };
      u.onerror = ev => { if (ev.error !== "interrupted" && ev.error !== "canceled") { setSpk(false); toast(t("noVoice")); } };
      speak.keep.push(u); ss.speak(u); });
    setTimeout(() => { if (!started && !ss.speaking && spk) { setSpk(false); toast(t("noVoice")); } }, 4000);
  }, busy ? 120 : 0);
}
function clear() { ["token", "card", "cardAt"].forEach(k => localStorage.removeItem(k)); S.token = ""; S.card = null; S.at = 0; S.chat = null; S.pp = null; }   // shared phones: nothing of the last farmer stays
async function load() {
  try {
    const r = await fetch(API + "/farmer/me", { headers: { Authorization: "Bearer " + S.token } }); S.online = true;
    if (r.ok) { S.card = await r.json(); S.at = Date.now(); localStorage.card = JSON.stringify(S.card); localStorage.cardAt = S.at; if (S.card.fpo_phone) localStorage.fpoPhone = S.card.fpo_phone; S.view = S.view === "phone" || S.view === "otp" || S.view === "chat" ? S.view : wantPhone() ? "phone" : "card"; if (S.online) setTimeout(() => void syncOfflineRequests(), 0); }
    else if (r.status === 401) { clear(); S.view = "msg"; S.msg = "user:ex"; }
    else { const d = (await r.json().catch(() => ({}))).detail || ""; S.view = "msg"; S.msg = /published/i.test(d) ? "clock:nr" : "alert:np"; }
  } catch { S.online = false; S.view = S.card ? "card" : "msg"; S.msg = "off:ns"; }
  render();
  pushInit();
}
async function login() {
  const id = $("#fid").value.trim(), pin = $("#pin").value.replace(/\s/g, ""); S.err = "";
  if (!API || /YOUR-BACKEND/.test(API)) { S.err = t("srv", { c: "config.js" }); return render(); }   // backend URL never set
  if (!/^\d+$/.test(id) || !/^\d{6}$/.test(pin)) { S.err = t("fmt"); return render(); }
  try {
    const r = await fetch(API + "/farmer/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ farmer_id: +id, pin }) });
    if (r.ok) { clear(); S.token = localStorage.token = (await r.json()).token; localStorage.fid = id; S.view = "boot"; return load(); }
    if (r.status === 429) { S.view = "msg"; S.msg = "lock:lk"; }
    else if (r.status === 401) S.err = t("wrong");
    else if (r.status === 422) S.err = t("fmt");
    else if (r.status === 503) S.err = t("dis");
    else { console.error("login failed", r.status, API); S.err = t("srv", { c: r.status }); }   // 404 here = wrong backend address in config.js
  } catch { S.err = t("net"); }
  render();
}

const ex = () => { clear(); S.view = "msg"; S.msg = "user:ex"; };
async function phSend() {   // asks the server to text a code; nothing is stored until the code comes back right
  const v = ($("#ph") ? $("#ph").value : S.ph || "").trim(); S.ph = v; S.err = "";
  if (v.replace(/\D/g, "").length < 8) { S.err = t("phBad"); return render(); }
  try {
    const r = await authed("/farmer/phone/start", { method: "POST", body: JSON.stringify({ phone: v, lang: S.lang }) });
    if (r.ok) { const j = await r.json(); S.masked = j.to; S.demo = j.demo_otp || ""; S.view = "otp"; return render(); }
    if (r.status === 401) ex(); else S.err = r.status === 422 ? t("phBad") : r.status === 429 ? t("phWait") : t("phFail");
  } catch { S.err = t("net"); }
  render();
}
async function phVerify() {
  const c = $("#otp").value.trim(); S.err = "";
  if (!/^\d{6}$/.test(c)) { S.err = t("otFmt"); return render(); }
  try {
    const r = await authed("/farmer/phone/verify", { method: "POST", body: JSON.stringify({ code: c }) });
    if (r.ok) { S.view = "boot"; await load(); return toast(t("phOk", { n: S.masked || "" })); }
    if (r.status === 401) ex(); else { const d = (await r.json().catch(() => ({}))).detail || ""; S.err = r.status === 429 ? t("otMany") : r.status === 422 ? t("otFmt") : /expired/i.test(d) ? t("otOld") : t("otBad"); }
  } catch { S.err = t("net"); }
  render();
}
async function pushInit() {   // does the server do push, and is this phone already subscribed? Quiet: shows the row only if usable
  if (!pushOK || !S.token || !S.online) return;
  try {
    const k = await (await fetch(API + "/farmer/push/key")).json();
    const sub = k.enabled && Notification.permission === "granted" ? await (await navigator.serviceWorker.ready).pushManager.getSubscription() : null;
    const next = { key: k.enabled ? k.public_key : null, on: !!sub };
    if (!S.push || S.push.key !== next.key || S.push.on !== next.on) { S.push = next; if (S.view === "card") render(); }
    if (sub) authed("/farmer/push/subscribe", { method: "POST", body: JSON.stringify({ subscription: sub.toJSON(), lang: S.lang }) }).catch(() => {});   // keeps the language and owner current
  } catch { /* offline or server without push: row stays hidden */ }
}
async function pnAdd() {
  try {
    if (await Notification.requestPermission() !== "granted") return render();
    const reg = await navigator.serviceWorker.ready;
    const sub = (await reg.pushManager.getSubscription()) || await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64u(S.push.key) });
    const r = await authed("/farmer/push/subscribe", { method: "POST", body: JSON.stringify({ subscription: sub.toJSON(), lang: S.lang }) });
    if (r.status === 401) { ex(); return render(); }
    if (!r.ok) throw 0;
    S.push.on = true; render(); toast(t("pnOk"));
  } catch { toast(t("pnFail")); }
}
async function pnOff() {
  try {
    const sub = await (await navigator.serviceWorker.ready).pushManager.getSubscription();
    if (sub) { await authed("/farmer/push/unsubscribe", { method: "POST", body: JSON.stringify({ endpoint: sub.endpoint }) }).catch(() => {}); await sub.unsubscribe(); }
    S.push.on = false; render(); toast(t("pnGone"));
  } catch { toast(t("pnFail")); }
}
async function pushDrop(token = S.token) {   // on log out: this phone must stop receiving the last farmer's updates (shared phones)
  if (!pushOK) return;
  try {
    const sub = await (await navigator.serviceWorker.ready).pushManager.getSubscription();
    if (sub) { await fetch(API + "/farmer/push/unsubscribe", { method: "POST", headers: { "Content-Type": "application/json", Authorization: "Bearer " + token }, body: JSON.stringify({ endpoint: sub.endpoint }) }).catch(() => {}); await sub.unsubscribe(); }
  } catch { /* nothing to drop */ }
}
async function phRemove() {
  if (!confirm(t("phRmQ"))) return;
  try {
    const r = await authed("/farmer/phone", { method: "DELETE" });
    if (r.status === 401) { ex(); return render(); }
    if (r.ok) { S.card.phone = { registered: false, masked: null }; localStorage.card = JSON.stringify(S.card); localStorage[skipKey()] = Date.now(); render(); toast(t("phOff")); }
  } catch { toast(t("net")); }
}
// ---- consent state for this farmer comes with the card (GET /farmer/me -> consent); the phone only asks when it has to.
const cn = () => (S.card && S.card.consent) || {};
const aiOk = () => !!cn().ai, voiceOk = () => !!cn().voice;
function openConsent(voice) {   // the privacy question: before the first AI message, when the notice changed, or from Privacy
  stopRec(true); hush(); S.err = ""; S.cn = { voice: !!voice || voiceOk(), busy: false, from: S.view }; S.view = "consent"; render();
}
async function cnSend(ai) {
  const n = S.cn || (S.cn = {}); if (n.busy) return;
  const box = $("#cnv"); n.voice = !!(box && box.checked); n.busy = true; S.err = "";
  const x = await cApi("/farmer/consent", "POST", { version: CONSENT_V, ai, voice: ai && n.voice });
  n.busy = false;
  if (!x) { S.err = t("net"); return render(); }
  if (x.r.status === 401) { ex(); return render(); }
  if (x.r.status === 409) { S.err = t("cnOld"); return render(); }
  if (!x.r.ok) { S.err = t("cFail"); return render(); }
  S.card.consent = x.j; localStorage.card = JSON.stringify(S.card);
  if (n.from === "privacy") { S.view = "privacy"; return render(); }
  const C = CH(); C.msgs = []; C.draft = null; C.form = !x.j.ai; C.focus = true; S.view = "chat"; render(); chatReqs();
}
async function pvWd() {   // take everything back; the server also deletes this farmer's saved chat messages
  stopRec(true);
  try {
    const r = await authed("/farmer/consent", { method: "DELETE" });
    if (r.status === 401) { ex(); return render(); }
    if (!r.ok) return toast(t("cFail"));
    S.card.consent = await r.json(); localStorage.card = JSON.stringify(S.card); S.chat = null; render(); toast(t("pvGone"));
  } catch { toast(t("net")); }
}
function consentView() {
  const n = S.cn || {}, err = S.err ? `<div class="err" role="alert">${esc(S.err)}</div>` : "", say = k => `<span style="font-size:19px;color:#3E5247">${t(k)}</span>`;
  return `<div class="body"><div class="row"><button class="link" data-act="home">\u2039 ${t("back")}</button>${langBar()}</div>
    <div class="ico" style="margin-top:12px">${ic("lock")}</div><h1 class="mid" style="font-size:30px;margin:6px 0 0">${t("cnT")}</h1>
    <div class="col" style="gap:14px">${say("cnWhat")}${say("cnNot")}
    ${SR ? `<label style="flex-direction:row;align-items:flex-start;gap:12px;font-weight:400;font-size:19px"><input id="cnv" type="checkbox"${n.voice ? " checked" : ""} style="width:30px;min-height:30px;padding:0;flex:none;margin-top:2px"><span>${t("cnVoice")}</span></label>` : ""}
    ${say("cnNoForm")}${say("cnKeep")}</div>
    ${err}<div class="col" style="margin-top:auto;gap:12px">${btn("cnYes", t("cnYes"), "green")}${btn("cnNo", t("cnNo"), "line")}</div></div>`;
}
function privacyView() {
  const c = cn(), say = k => `<span style="font-size:18px;color:#3E5247">${t(k)}</span>`;
  const when = c.at ? new Date(c.at * 1000).toLocaleDateString((S.lang === "en" ? "en" : S.lang) + "-IN", { day: "numeric", month: "short", year: "numeric" }) : "";
  return `<div class="body"><div class="row"><button class="link" data-act="home">\u2039 ${t("back")}</button>${langBar()}</div>
    <div class="ico" style="margin-top:12px">${ic("lock")}</div><h1 class="mid" style="font-size:30px;margin:6px 0 0">${t("pvT")}</h1>
    <section class="slip" style="padding-top:12px"><div style="padding-top:8px;font-size:20px"><b>${t(c.ai ? "pvAiOn" : "pvAiOff")}</b></div>
      <div style="padding-top:8px;font-size:20px"><b>${t(c.voice ? "pvVoOn" : "pvVoOff")}</b></div>
      ${when ? `<div class="note" style="padding-top:8px;order:0">${t("pvDate", { d: esc(when) })}</div>` : ""}</section>
    <div class="col" style="gap:12px">${say("cnWhat")}${say("cnNot")}${say("cnKeep")}</div>
    <div class="col" style="margin-top:auto;gap:12px">${c.ai ? btn("pvWd", t("pvWd"), "amber") : ""}${btn("cnOpen", t("pvAllow"), c.ai ? "line" : "green")}</div></div>`;
}
// ---- Asking the FPO for a change. The farmer types (or fills a form); the server works out the new numbers, the
// farmer confirms, and the FPO decides. Nothing here changes the plan: the card only changes when the FPO approves.
const FLD = { qty_kg: "fQty", ready_hr: "fReady", deadline_hr: "fDead" };
const ECODE = { empty: "e0", twice: "e1", qty_range: "e2", ready_neg: "e3", deadline_max: "e4", order: "e5", same: "e6",
  already_out: "e7", already_in: "e8", inactive: "e9", date_past: "e10", no_clock: "e11",
  already_hauled: "e12", waiting_truck: "e13", not_lower: "e14", no_card: "e15", quote_range: "e16" };
const RSN = { too_late: "r1", not_possible: "r2", capacity: "r3", other: "r4" };
const STW = { pending: "sP", approved: "sA", rejected: "sR", withdrawn: "sW", expired: "sE", superseded: "sS" };
const chatInit = () => ({ msgs: [], text: "", busy: false, draft: null, form: false, reqs: null, f: { field: "qty_kg", how: "set", v: "", day: "" }, focus: true, mic: "" });
const CH = () => S.chat || (S.chat = chatInit());
const chatOk = () => !!(S.token && S.card && S.view === "card");
function fab() {   // The structured form also works offline; only free-text AI needs a connection.
  const b = $("#fab"), on = chatOk(); b.hidden = !on; document.body.classList.toggle("hasfab", on);
  if (on) { b.innerHTML = ic("chat"); b.setAttribute("aria-label", t("chat")); b.title = t("chat"); }
}
function chatFocus() {
  const C = S.chat;
  // Listening only makes sense while the message box is on screen and the language has not changed under it.
  if (REC && (S.view !== "chat" || !C || !$("#cq") || REC.lang !== (SPEECH[S.lang] || "en-IN"))) { stopRec(true); return render(); }   // redraw without the "listening" line
  if (S.view !== "chat" || !C || !C.focus) return; C.focus = false; const el = $("#cq"); if (el) el.focus();
}
// ---- Speaking instead of typing: the phone's own speech recognition (Chrome on Android; the audio goes to the
// browser vendor's service, so it needs internet). Where the browser has none, no button is shown. The words land in
// the message box for the farmer to check and send; nothing is sent by itself.
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
let REC = null;
function stopRec(drop) {   // drop: throw away what was heard (the screen changed); otherwise stop() keeps it
  const r = REC; if (!r) return;
  if (drop) { REC = null; if (S.chat) S.chat.mic = ""; try { r.abort(); } catch { /* already stopped */ } }
  else try { r.stop(); } catch { /* already stopped */ }
}
function cMic() {
  const C = CH(); if (!SR || C.busy) return;
  if (!voiceOk()) return openConsent(true);   // speaking is its own permission
  if (REC) return stopRec();   // tap again: stop, and keep what was heard
  const base = ($("#cq") ? $("#cq").value : C.text).trim(); let heard = "";
  const r = new SR(); r.lang = SPEECH[S.lang] || "en-IN"; r.interimResults = true; r.continuous = false; r.maxAlternatives = 1;
  r.onresult = e => {
    heard = [...e.results].map(x => x[0].transcript).join(" ").trim();
    C.text = (base ? base + " " : "") + heard; const el = $("#cq"); if (el && REC === r) el.value = C.text;
  };
  r.onerror = e => { if (REC !== r) return;
    C.mic = e.error === "not-allowed" || e.error === "service-not-allowed" ? "cMicDenied" : e.error === "no-speech" ? "cMicNone"
      : e.error === "network" ? "cMicNet" : e.error === "aborted" ? "" : "cMicFail"; };
  r.onend = () => { if (REC !== r) return; REC = null; if (C.mic === "on") C.mic = heard ? "" : "cMicNone"; C.focus = false; if (S.view === "chat") render(); };
  REC = r; C.mic = "on";
  try { r.start(); } catch { REC = null; C.mic = "cMicFail"; }
  render();
}
const lineTxt = l => l.field === "trader_quote_per_kg" ? t(l.from ? "pJoin" : "pJoin0", { q: esc(l.to), v: esc(l.from) })
  : l.field === "active" ? t(l.to === "out" ? "pOut" : "pIn")
  : t(FLD[l.field]) + ": " + (l.field === "qty_kg" ? esc(l.from) + " \u2192 " + esc(l.to)
    : esc(tshow(l.from)) + (l.from_day ? " (" + esc(dayTxt(l.from_day)) + ")" : "") + " \u2192 " + esc(tshow(l.to)) + (l.to_day ? " (" + esc(dayTxt(l.to_day)) + ")" : ""));
const mtext = m => esc(m.k ? t(m.k, m.v) : m.text);
// Structured offline requests use IndexedDB (with a localStorage fallback for older browsers).
const offlineKey = () => `farmroute.offlineRequests.${S.card && S.card.farmer_id || "unknown"}`;
let OFFLINE_CACHE = [];
function offlineItems() { return OFFLINE_CACHE; }
function openOfflineDb() {
  return new Promise((resolve, reject) => {
    if (!("indexedDB" in window)) return reject(new Error("IndexedDB unavailable"));
    const req = indexedDB.open("farmroute-offline", 1);
    req.onupgradeneeded = () => { if (!req.result.objectStoreNames.contains("requests")) req.result.createObjectStore("requests", { keyPath: "id" }); };
    req.onsuccess = () => resolve(req.result); req.onerror = () => reject(req.error);
  });
}
async function loadOfflineItems() {
  const farmerId = S.card && S.card.farmer_id;
  if (!farmerId) { OFFLINE_CACHE = []; return OFFLINE_CACHE; }
  try {
    const db = await openOfflineDb();
    const all = await new Promise((resolve, reject) => { const tx = db.transaction("requests", "readonly"); const r = tx.objectStore("requests").getAll(); r.onsuccess = () => resolve(r.result); r.onerror = () => reject(r.error); });
    db.close(); OFFLINE_CACHE = all.filter(x => x.farmer_id === farmerId);
  } catch { try { OFFLINE_CACHE = JSON.parse(localStorage.getItem(offlineKey()) || "[]"); } catch { OFFLINE_CACHE = []; } }
  // A tab may close or the browser may be killed while a request is marked syncing.
  // The server's idempotency key makes replay safe, so recover these rows on next launch.
  let recovered = false;
  OFFLINE_CACHE = OFFLINE_CACHE.map(item => {
    if (item.status !== "syncing") return item;
    recovered = true;
    return { ...item, status: "queued", error: "" };
  });
  if (recovered) await saveOfflineItems(OFFLINE_CACHE);
  return OFFLINE_CACHE;
}
async function saveOfflineItems(items) {
  OFFLINE_CACHE = items;
  const farmerId = S.card && S.card.farmer_id;
  try {
    const db = await openOfflineDb();
    await new Promise((resolve, reject) => { const tx = db.transaction("requests", "readwrite"); const store = tx.objectStore("requests");
      store.getAll().onsuccess = e => { (e.target.result || []).filter(x => x.farmer_id === farmerId).forEach(x => store.delete(x.id)); items.forEach(x => store.put({ ...x, farmer_id: farmerId })); };
      tx.oncomplete = resolve; tx.onerror = () => reject(tx.error); }); db.close();
  } catch { localStorage.setItem(offlineKey(), JSON.stringify(items)); }
}
async function stageOfflineRequest(structured) {
  const C = CH(); C.offlinePending = structured; render();
}
function offlineRequestSummary(structured) {
  if (structured.participation === "cancel") return t("fCancel");
  if (structured.participation === "rejoin") return t("wBtn");
  if (structured.pool_join) return `${t("fJoin")}: ₹${structured.pool_join.quote_per_kg}/kg`;
  return (structured.changes || []).map(c => {
    const label = t(FLD[c.field] || c.field);
    if (c.mode === "at") {
      const dayKey = ({ today: "dToday", tomorrow: "dTom", day_after_tomorrow: "dAfter" })[c.day] || "dNone";
      return `${label}: ${t(dayKey)} ${c.clock}`;
    }
    const amount = Math.abs(Number(c.value) || 0);
    const modeKey = c.field === "qty_kg"
      ? (c.mode === "set" ? "hQs" : c.value < 0 ? "hQl" : "hQm")
      : (c.mode === "set" ? "hTs" : c.value < 0 ? "hTl" : "hTm");
    const val = c.field === "qty_kg" ? `${amount} kg` : `${amount} h`;
    return `${label}: ${t(modeKey)} ${val}`;
  }).join("; ");
}
async function queueOfflineRequest(structured) {
  await loadOfflineItems();
  const items = offlineItems(), signature = JSON.stringify(structured);
  if (items.some(x => x.signature === signature && ["queued", "syncing", "synced"].includes(x.status))) {
    CH().offlinePending = null; CH().msgs.push({ k: "offlineDuplicate" }); render(); return;
  }
  const id = `${S.card.farmer_id}-${crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`}`;
  items.push({ id, signature, structured, created_at: Date.now(), submitted_at: Date.now() / 1000, status: "queued", request_id: null, error: "" });
  await saveOfflineItems(items); CH().offlinePending = null; CH().msgs.push({ k: "offlineQueued" }); render();
  if (S.online) void syncOfflineRequests();
}
let OFFLINE_SYNCING = false, OFFLINE_RETRY_TIMER = null, OFFLINE_RETRY_COUNT = 0;
function scheduleOfflineRetry() {
  if (OFFLINE_RETRY_TIMER) return;
  const delay = Math.min(60000, 2000 * (2 ** Math.min(OFFLINE_RETRY_COUNT++, 5)));
  OFFLINE_RETRY_TIMER = setTimeout(() => { OFFLINE_RETRY_TIMER = null; void syncOfflineRequests(); }, delay);
}
async function syncOfflineRequests() {
  if (OFFLINE_SYNCING || !S.token || !S.online || !S.card) return;
  OFFLINE_SYNCING = true;
  let transient = false;
  try {
    await loadOfflineItems(); const items = offlineItems();
    for (const item of items) {
      if (item.status !== "queued") continue;
      item.status = "syncing"; await saveOfflineItems(items);
      const x = await cApi("/farmer/offline-requests", "POST", {
        client_request_id: item.id, structured: item.structured, submitted_at: item.submitted_at
      });
      if (x && x.r.ok && x.j && x.j.status === "synced" && x.j.request_id) {
        item.request_id = x.j.request_id; item.status = "synced"; item.error = ""; OFFLINE_RETRY_COUNT = 0;
      } else if (!x || x.r.status === 408 || x.r.status === 425 || x.r.status === 429 || x.r.status >= 500) {
        // Timeouts, throttling and server/network errors are retryable; do not strand
        // a farmer behind a manual retry for a temporary connectivity problem.
        item.status = "queued"; item.error = ""; transient = true;
        if (!x) S.online = navigator.onLine !== false;
      } else {
        item.status = x.r.status === 409 ? "conflict" : "failed";
        item.error = x.j && (x.j.detail || x.j.message) || t("offlineFailed");
      }
      await saveOfflineItems(items);
      if (transient) break;
    }
    if (S.view === "chat") { await chatReqs(); render(); }
  } finally {
    OFFLINE_SYNCING = false;
    if (transient && S.online) scheduleOfflineRetry();
  }
}
window.addEventListener("online", () => { S.online = true; OFFLINE_RETRY_COUNT = 0; if (S.view === "chat") render(); void syncOfflineRequests(); });
window.addEventListener("offline", () => { S.online = false; if (S.view === "chat") render(); });
function chatView() {
  if (!OFFLINE_CACHE.length && S.card && window.__offLoaded !== S.card.farmer_id) { window.__offLoaded = S.card.farmer_id; void loadOfflineItems().then(() => { if (S.view === "chat") render(); }); }   // load once per farmer: an empty queue used to re-render this screen forever and steal focus from the text box
  const C = CH(), f = C.f, time = f.field !== "qty_kg", d = C.draft;
  const bub = m => `<div style="align-self:${m.me ? "flex-end" : "flex-start"};max-width:90%;padding:12px 14px;border-radius:14px;${m.me ? "background:#1E4D3A;color:#fff" : "background:#F2F6F3"}">${mtext(m)}</div>`;
  const opt = (v, k, cur) => `<option value="${v}"${v === cur ? " selected" : ""}>${t(k)}</option>`;
  const hk = time ? { set: "hTs", more: "hTm", less: "hTl" } : { set: "hQs", more: "hQm", less: "hQl" };
  const bottom = C.busy ? `<div class="note" role="status" style="font-size:17px">${t("cBusy")}</div>`
    : C.offlinePending ? `<section class="slip" style="padding-top:12px"><b>${t("offlineReview")}</b><p>${t("offlineExplain")}</p><div style="font-size:19px">${esc(offlineRequestSummary(C.offlinePending))}</div></section>${btn("offlineConfirm", t("offlineConfirm"), "green")}${btn("offlineCancel", t("offlineCancel"), "line")}`
    : d ? `<section class="slip" style="padding-top:12px"><b>${t("cUnd")}</b>${d.lines.map(l => `<div style="padding-top:10px;font-size:20px">${lineTxt(l)}</div>`).join("")}</section>${btn("cYes", t("cYes"), "green")}${btn("cNo", t("cNo"), "line")}`
    : C.form || !aiOk() || !S.online ? (() => {
      const out = !!(S.card && S.card.status === "withdrawn"), fld = out ? "rejoin" : f.field, tm = fld === "ready_hr" || fld === "deadline_hr", canJoin = !!(S.card && S.card.status === "farmgate");
      const opts = out ? `<option value="rejoin" selected>${t("wBtn")}</option>`
        : Object.keys(FLD).map(k => opt(k, FLD[k], f.field)).join("") + opt("cancel", "fCancel", f.field) + (canJoin ? opt("join", "fJoin", f.field) : "");
      const more = out || fld === "cancel" ? "" : fld === "join" ? `<label>${t("cQuote")}<input id="cv" type="number" inputmode="decimal" step="any" min="0" value="${esc(f.v)}" style="letter-spacing:0"></label>` : `<label>${t("cHow")}<select id="ch">${["set", "more", "less"].map(k => opt(k, hk[k], f.how)).join("")}</select></label>
        ${tm && f.how === "set" ? `<label>${t("cDay")}<select id="cdy">${[["", "dNone"], ["today", "dToday"], ["tomorrow", "dTom"], ["day_after_tomorrow", "dAfter"]].map(([v, k]) => opt(v, k, f.day)).join("")}</select></label>` : ""}
        <label>${t("cVal")}<input id="cv" type="${time && f.how === "set" ? "time" : "number"}" inputmode="decimal" step="any" min="0" value="${esc(f.v)}" style="letter-spacing:0"></label>`;
      return `<label>${t("cFld")}<select id="cf">${opts}</select></label>${more}${btn("cFormSend", t("cSend"), "green")}${aiOk() ? `<button class="link" data-act="cTxtOn">${t("cTxt")}</button>` : `<button class="link" data-act="cnOpen">${t("cnAsk")}</button>`}`; })()
    : `<div class="col" style="gap:6px"><label for="cq" class="note" style="font-size:16px;order:0">${t("cHint")}</label>
      <div style="position:relative"><input id="cq" value="${esc(C.text)}" placeholder="${esc(t("cPh"))}" maxlength="300" autocomplete="off" style="letter-spacing:0;font-size:19px${SR ? ";padding-right:64px" : ""}">${SR ? `<button type="button" class="mic${C.mic === "on" ? " on" : ""}" data-act="cMic" aria-label="${esc(t("cMic"))}" aria-pressed="${C.mic === "on"}">${ic(C.mic === "on" ? "stop" : "mic")}</button>` : ""}</div>
      ${C.mic ? `<div class="note" role="status" style="font-size:17px;order:0">${t(C.mic === "on" ? "cMicOn" : C.mic)}</div>` : ""}</div>
      ${btn("cSend", t("cSend"), "green")}<button class="link" data-act="cFormOn">${t("cForm")}</button>`;
  const rs_ = (C.reqs || []).filter(r => r.status !== "draft");
  const reqs = !rs_.length ? "" : `<h2 style="font-size:22px;margin:8px 0 0">${t("cMine")}</h2>` + rs_.map(r => `<section class="slip" style="padding-top:10px">
      <div><b>${t(STW[r.status] || "cFail")}</b>${r.status === "rejected" && RSN[r.reason_code] ? ": " + t(RSN[r.reason_code]) : ""}</div>
      ${r.submitted_by === "operator" ? `<div style="padding-top:6px;font-size:17px;color:#3E5247">${t("asBy", { n: esc(r.assisted_by || "") })}</div>` : ""}
      ${r.changes.map(l => `<div style="padding-top:6px">${lineTxt(l)}</div>`).join("")}
      ${r.status === "pending" ? `<button class="link" data-act="cWd" data-id="${r.id}">${t("cWd")}</button>` : ""}</section>`).join("");
  const offline = offlineItems();
  const offlinePanel = offline.length ? `<h2 style="font-size:22px;margin:12px 0 0">${t("offlineStatus")}</h2>` + offline.map(x => `<section class="slip" style="padding:9px 12px"><b>${t(x.status === "queued" ? "offlineWaiting" : x.status === "syncing" ? "offlineSyncing" : x.status === "synced" ? "offlineSynced" : x.status === "conflict" ? "offlineConflict" : "offlineFailed")}</b><div style="font-size:13px;color:#52645A">${new Date(x.created_at).toLocaleString()}</div>${x.status === "failed" ? `<button class="link" data-act="offlineRetry" data-id="${esc(x.id)}">${t("offlineRetry")}</button>` : ""}</section>`).join("") : "";
  return `<div class="body"><div class="row"><button class="link" data-act="home">\u2039 ${t("back")}</button>${langBar()}</div>
    <h1 class="mid" style="font-size:30px">${t("cTitle")}</h1>
    ${!S.online ? `<div class="off" role="status">${ic("off")}<span>${t("offlineExplain")}</span></div>` : ""}
    <div class="col" style="gap:10px;align-items:stretch" aria-live="polite">${C.msgs.map(bub).join("")}</div>${bottom}${offlinePanel}${reqs}</div>`;
}
// One call to the backend with the farmer's token; null when the phone cannot reach it.
async function cApi(path, method, body) {
  try {
    const r = await authed(path, method === "POST" ? { method, body: body === undefined ? undefined : JSON.stringify(body) } : {});
    S.online = true; return { r, j: await r.json().catch(() => ({})) };
  } catch { return null; }
}
const cFail = (C, x) => { if (x && x.r.status === 401) { ex(); return render(); }
  C.msgs.push({ k: !x ? "net" : x.r.status === 429 ? "cMany" : x.r.status === 409 ? "cClosed" : "cFail" }); render(); };
async function chatReqs() {
  await loadOfflineItems();
  const x = await cApi("/farmer/requests");
  if (x && x.r.status === 401) { ex(); return render(); }
  if (x && x.r.ok && S.chat) S.chat.reqs = x.j.requests;
  if (S.view === "chat") render();
}
async function cChat(body) {   // text or form -> either a card to confirm, a question, a refusal, or "use the form"
  const C = CH(); C.busy = true; render();
  const x = await cApi("/farmer/chat", "POST", body); C.busy = false; C.focus = true;
  if (x && x.r.status === 403 && x.j.code === "consent_required") { S.card.consent = { ...cn(), ai: false, voice: false, decided: false }; return openConsent(false); }
  if (!x || !x.r.ok) return cFail(C, x);
  const j = x.j;
  if (j.status === "confirm") { C.draft = { id: j.request_id, lines: j.changes }; C.focus = false; }
  else if (j.status === "llm_unavailable") { C.form = true; C.focus = false; C.msgs.push({ k: "cLlm" }); }
  else if (j.status === "clarify") C.msgs.push(j.code === "empty" ? { k: "e0" } : { text: j.message });
  else C.msgs.push(ECODE[j.code] ? { k: ECODE[j.code], v: { m: (j.params || {}).max, q: (j.params || {}).quote, v: (j.params || {}).expected } } : { text: j.message || "" });
  render();
}
function cSend() {
  stopRec(true);
  const C = CH(), q = ($("#cq") ? $("#cq").value : C.text).trim(); if (!q || C.busy) return;
  C.msgs.push({ me: 1, text: q }); C.text = ""; return cChat({ message: q });
}
function cFormSend() {
  const C = CH(), f = C.f; if (C.busy) return; let v;
  const sendStructured = body => { if (!S.online) return stageOfflineRequest(body.structured); return cChat(body); };
  if (S.card && S.card.status === "withdrawn") return sendStructured({ structured: { participation: "rejoin" } });
  if (f.field === "cancel") return sendStructured({ structured: { participation: "cancel" } });
  if (f.field === "join") {   // "my trader pays less": the price is per kg, the server checks it against the expected price
    const q = parseFloat(String(f.v).replace(",", "."));
    if (!isFinite(q) || q <= 0) { C.msgs.push({ k: "e0" }); return render(); }
    return sendStructured({ structured: { pool_join: { quote_per_kg: q } } });
  }
  if (f.field !== "qty_kg" && f.how === "set" && f.day) {   // a time on a named day: the server works out the hour
    if (!/^\d{1,2}:\d{2}$/.test(f.v)) { C.msgs.push({ k: "e0" }); return render(); }
    return sendStructured({ structured: { changes: [{ field: f.field, mode: "at", day: f.day, clock: f.v }] } });
  }
  if (f.field !== "qty_kg" && f.how === "set") { const m = /^(\d{1,2}):(\d{2})$/.exec(f.v); v = m ? +m[1] + +m[2] / 60 : NaN; }
  else v = parseFloat(String(f.v).replace(",", "."));
  if (!isFinite(v) || (f.how !== "set" && v < 0)) { C.msgs.push({ k: "e0" }); return render(); }
  return sendStructured({ structured: { changes: [{ field: f.field, mode: f.how === "set" ? "set" : "shift", value: f.how === "less" ? -v : v }] } });
}
async function cYes() {
  const C = CH(); if (!C.draft || C.busy) return; C.busy = true; render();
  const x = await cApi(`/farmer/requests/${C.draft.id}/confirm`, "POST"); C.busy = false; C.draft = null;
  if (x && x.r.ok) { C.msgs.push({ k: "cSent" }); C.focus = false; render(); return chatReqs(); }
  if (x && x.r.status === 409) { C.msgs.push({ k: x.j.code === "max_pending" ? "cMax" : x.j.code === "duplicate" ? "cDup" : x.j.code === "closed" || /closed/i.test(x.j.detail || "") ? "cClosed" : "cStale" }); C.focus = true; return render(); }
  cFail(C, x);
}
function cNo() {
  const C = CH(), id = C.draft && C.draft.id; C.draft = null; C.focus = true; render();
  if (id) cApi(`/farmer/requests/${id}/withdraw`, "POST");   // tidy up the unsent draft; nothing waits on the answer
}
async function cWd(a) {
  const id = +a.dataset.id; if (!id) return;
  const x = await cApi(`/farmer/requests/${id}/withdraw`, "POST");
  if (x && x.r.status === 401) { ex(); return render(); }
  chatReqs();
}
function withdrawnView(c) {
  return `<div class="body"><div class="row"><span class="note">Farmroute</span>${langBar()}</div><div class="ico">${ic("alert")}</div>
    <h1 class="mid" style="font-size:32px;margin:6px 0 0">${t("wT")}</h1><span class="note" style="font-size:19px">${t("wB")}</span>
    <div class="col" style="margin-top:auto;gap:12px">${btn("rejoin", t("wBtn"), "green")}${callBtn()}</div></div>`;
}
const CHAT = { cMic, qJoin() {   // from "check a trader's offer": hand that offer to the chat as a join-the-pooling request
    const q = parseFloat(($("#q") || {}).value); if (!(q > 0)) return; hush(); const C = CH(); C.msgs = []; C.draft = null; C.focus = false;
    S.err = ""; S.view = "chat"; render(); chatReqs(); cChat({ structured: { pool_join: { quote_per_kg: q } } }); }, rejoin() { hush(); const C = CH(); C.msgs = []; C.draft = null; C.focus = false; S.err = ""; S.view = "chat"; render(); chatReqs(); cChat({ structured: { participation: "rejoin" } }); }, chat() { hush(); if (S.online && !cn().decided) return openConsent(false); const C = CH(); C.focus = true; C.form = !aiOk(); S.err = ""; S.view = "chat"; render(); chatReqs(); },
  cnYes() { cnSend(true); }, cnNo() { cnSend(false); }, cnOpen() { openConsent(false); }, pvOpen() { hush(); S.err = ""; S.view = "privacy"; render(); }, pvWd,
  cSend, cFormSend, cYes, cNo, cWd, offlineConfirm() { const C = CH(), body = C.offlinePending; if (body) void queueOfflineRequest(body); }, offlineCancel() { CH().offlinePending = null; render(); }, offlineRetry(a) { const xs = offlineItems(); const x = xs.find(q => q.id === a.dataset.id); if (x) { x.status = "queued"; x.error = ""; void saveOfflineItems(xs).then(() => syncOfflineRequests()); render(); } }, cFormOn() { CH().form = true; render(); }, cTxtOn() { const C = CH(); C.form = false; C.focus = true; render(); } };
document.addEventListener("input", e => { const C = S.chat; if (!C) return; if (e.target.id === "cq") C.text = e.target.value; else if (e.target.id === "cv") C.f.v = e.target.value; });
document.addEventListener("change", e => {   // the form's drop-downs change what kind of value the box takes
  const C = S.chat, id = e.target.id; if (!C || (id !== "cf" && id !== "ch" && id !== "cdy")) return;
  if (id === "cdy") { C.f.day = e.target.value; return render(); }
  if (id === "cf") C.f.field = e.target.value; else C.f.how = e.target.value; C.f.v = ""; render();
});
const ACT = { ...CHAT, login, pinEye(b) { const i = $("#pin"); if (!i) return; const show = i.type === "password"; i.type = show ? "text" : "password"; b.innerHTML = ic(show ? "eyeoff" : "eye"); b.setAttribute("aria-label", t(show ? "eyeOff" : "eyeOn")); b.setAttribute("aria-pressed", String(show)); i.focus(); }, login0() { S.view = "login"; render(); }, home() { hush(); S.view = "card"; render(); }, slip() { hush(); S.view = "slip"; render(); }, quote() { hush(); S.view = "quote"; render(); }, passport: ppOpen,
  listen: speak, install() { if (!deferred) return; deferred.prompt(); deferred.userChoice.catch(() => {}).then(() => { deferred = null; render(); }); }, refresh: load, phSend, phVerify, phRm: phRemove, phSkip() { localStorage[skipKey()] = Date.now(); S.err = ""; S.view = "card"; render(); }, pnAdd, pnOff, phAdd() { S.err = ""; S.view = "phone"; render(); }, phChg() { S.err = ""; S.view = "phone"; render(); }, logout() { hush(); const done = pushDrop(S.token); clear(); S.push = null; S.view = "login"; render(); return done; } };
document.addEventListener("click", e => {
  const l = e.target.closest("[data-lang]"); if (l) { S.lang = localStorage.lang = l.dataset.lang; hush(); if (S.push && S.push.on) pushInit(); return render(); }
  const a = e.target.closest("[data-act]"); if (a) ACT[a.dataset.act](a);
});
if ("serviceWorker" in navigator) {   // new version found: reload by itself, or ask first if the farmer is typing
  const had = !!navigator.serviceWorker.controller; let going = false;
  navigator.serviceWorker.addEventListener("controllerchange", () => { if (!had || going) return; going = true; if (typing()) { toast(t("newVer")); toast.reload = true; } else location.reload(); });
  navigator.serviceWorker.addEventListener("message", e => { if (e.data === "farmroute-refresh" && S.token && !typing()) load(); });   // a push arrived while the app is open
  navigator.serviceWorker.register("sw.js").then(reg => { const chk = () => reg.update().catch(() => {}); document.addEventListener("visibilitychange", () => { if (!document.hidden) chk(); }); addEventListener("online", chk); }).catch(() => {});
}
document.addEventListener("click", e => { if (e.target.closest("#sp") && toast.reload) location.reload(); });
document.addEventListener("keydown", e => { if (e.key !== "Enter") return; if (e.target.id === "fid") { e.preventDefault(); $("#pin").focus(); } else if (e.target.id === "pin") login(); else if (e.target.id === "ph") phSend(); else if (e.target.id === "otp") phVerify(); else if (e.target.id === "cq") cSend(); else if (e.target.id === "cv") cFormSend(); });
addEventListener("online", () => S.token && load());
if (S.token) { S.view = S.card ? "card" : "boot"; if (S.card) render(); load(); } else { S.view = "login"; render(); }
