import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

final language = ValueNotifier<String>('en');
const _store = FlutterSecureStorage();
Future<void> restoreLanguage() async {
  try {
    final code = await _store.read(key: 'language');
    if (['te', 'hi', 'en'].contains(code)) language.value = code!;
  } catch (_) {}
}

class LanguagePicker extends StatelessWidget {
  const LanguagePicker({super.key});
  @override
  Widget build(BuildContext context) => DropdownButton<String>(
      value: language.value,
      isExpanded: true,
      items: const [
        DropdownMenuItem(value: 'en', child: Text('English')),
        DropdownMenuItem(value: 'te', child: Text('తెలుగు')),
        DropdownMenuItem(value: 'hi', child: Text('हिन्दी'))
      ],
      onChanged: (value) async {
        if (value == null) return;
        language.value = value;
        try {
          await _store.write(key: 'language', value: value);
        } catch (_) {}
      });
}

const Map<String, String> _en = {
  'appTitle': 'Hostel Attendance',
  'student': 'Student',
  'staff': 'Warden',
  'rollNumber': 'Roll number',
  'email': 'Email',
  'password': 'Password',
  'sendCode': 'Send code',
  'codeSent': 'Enter the 6-digit code sent to your email.',
  'code': '6-digit code',
  'signIn': 'Sign in',
  'signOut': 'Sign out',
  'back': 'Back',
  'networkError': 'Cannot reach the server. Check your internet connection.',
  'todayTitle': "Today's attendance",
  'todayPending': 'Roll calls and marking arrive in a later phase.',
  'hostel': 'Hostel',
  'blockRoom': 'Block / Room',
  'markingMode': 'Marking mode',
  'phoneLinked': 'This phone is linked to your account.',
  'students': 'Students',
  'requests': 'Phone changes',
  'search': 'Search name, roll number, room',
  'noRequests': 'No pending requests.',
  'approve': 'Approve',
  'reject': 'Reject',
  'reason': 'Reason',
  'cancel': 'Cancel',
  'confirm': 'Confirm',
  'survey': 'Pilot survey',
  'surveyPlace': 'What kind of spot is this?',
  'surveyCorner': 'Corner number',
  'surveyFloor': 'Floor (0 = ground)',
  'surveyNote': 'Note (room number, landmark)',
  'surveyRecord': 'Record this spot',
  'surveyWaiting': 'Waiting for GPS. Hold the phone still.',
  'surveyReading': 'Reading',
  'surveySaved': 'Saved.',
  'surveyNoFix': 'Saved: no GPS fix here within 45 seconds.',
  'surveyNoWifi': 'not on Wi-Fi',
  'surveyLocationOff': 'Turn on Location in the phone settings.',
  'surveyPermission': 'Allow precise location for this app, then try again.',
  'surveyCornerHelp':
      'Stand at the outside corner of the building. Number the corners in order as you walk around it: 1, 2, 3 ...',
  'place_room': 'Inside: room',
  'place_corridor': 'Inside: corridor',
  'place_courtyard': 'Inside: courtyard',
  'place_terrace': 'Inside: terrace',
  'place_common_area': 'Inside: common area / mess',
  'place_corner': 'Building corner (boundary)',
  'place_outside_5m': 'Outside: about 5 m from the wall',
  'place_outside_10m': 'Outside: about 10 m from the wall',
  'place_outside_20m': 'Outside: about 20 m from the wall',
};

const _labels = <String, List<String>>{
  "Check location": ["Check location", "స్థానం తనిఖీ", "स्थान जाँचें"],
  "Hostel location": [
    "Hostel location",
    "వసతి గృహ స్థానం",
    "छात्रावास का स्थान"
  ],
  "Send one GPS reading and the connected Wi-Fi access point ID. Only the check result is logged. This does not mark attendance.":
      [
    "Send one GPS reading and the connected Wi-Fi access point ID. Only the check result is logged. This does not mark attendance.",
    "GPS స్థానం, వైఫై ఐడీ పంపండి. ఫలితం మాత్రమే నమోదవుతుంది. ఇది హాజరు నమోదు చేయదు.",
    "GPS स्थान और वाई-फ़ाई आईडी भेजें। केवल परिणाम दर्ज होता है। इससे उपस्थिति दर्ज नहीं होती।"
  ],
  "Allow precise location while using the app in phone settings.": [
    "Allow precise location while using the app in phone settings.",
    "ఫోన్ సెట్టింగ్స్‌లో యాప్‌కు ఖచ్చితమైన స్థాన అనుమతి ఇవ్వండి.",
    "फ़ोन सेटिंग में ऐप को सटीक स्थान की अनुमति दें।"
  ],
  "Turn on location services and try again.": [
    "Turn on location services and try again.",
    "లొకేషన్ ఆన్ చేసి మళ్లీ ప్రయత్నించండి.",
    "स्थान चालू करके दोबारा प्रयास करें।"
  ],
  "GPS accuracy unavailable. Try again.": [
    "GPS accuracy unavailable. Try again.",
    "GPS సరిగ్గా పనిచేయడం లేదు. మళ్లీ ప్రయత్నించండి.",
    "GPS सटीक नहीं है। फिर कोशिश करें।"
  ],
  "Could not verify location. Contact your warden.": [
    "Could not verify location. Contact your warden.",
    "స్థానం నిర్ధారించలేకపోయాం. వార్డెన్‌ను సంప్రదించండి.",
    "स्थान सत्यापित नहीं हुआ। वार्डन से संपर्क करें।"
  ],
  "Show your student ID to your warden within five minutes and before the roll call ends.":
      [
    "Show your student ID to your warden within five minutes and before the roll call ends.",
    "ఐదు నిమిషాల్లో, హాజరు ముగిసే ముందు వార్డెన్‌కు మీ గుర్తింపు కార్డు చూపండి.",
    "पाँच मिनट के भीतर और रोल कॉल समाप्त होने से पहले वार्डन को छात्र पहचान पत्र दिखाएँ।"
  ],
  "Location verified for this check only.": [
    "Location verified for this check only.",
    "ఈ తనిఖీకి మాత్రమే స్థానం నిర్ధారించబడింది.",
    "स्थान केवल इस जाँच के लिए सत्यापित हुआ।"
  ],
  "Simulated location detected. Contact your warden.": [
    "Simulated location detected. Contact your warden.",
    "కృత్రిమ స్థానం గుర్తించాం. వార్డెన్‌ను సంప్రదించండి.",
    "नकली स्थान मिला। वार्डन से संपर्क करें।"
  ],
  "Check your phone clock and try again for a fresh GPS reading.": [
    "Check your phone clock and try again for a fresh GPS reading.",
    "ఫోన్ సమయం తనిఖీ చేసి మళ్లీ ప్రయత్నించండి.",
    "फ़ोन का समय जाँचें और फिर कोशिश करें।"
  ],
  "Weak GPS signal. Move closer to a window and retry.": [
    "Weak GPS signal. Move closer to a window and retry.",
    "GPS సిగ్నల్ బలహీనంగా ఉంది. కిటికీ దగ్గర ప్రయత్నించండి.",
    "GPS कमज़ोर है। खिड़की के पास जाकर फिर कोशिश करें।"
  ],
  "Too close to the boundary. Try farther inside.": [
    "Too close to the boundary. Try farther inside.",
    "సరిహద్దుకు దగ్గరగా ఉన్నారు. లోపలికి వెళ్లి ప్రయత్నించండి.",
    "सीमा के बहुत पास हैं। अंदर जाकर फिर कोशिश करें।"
  ],
  "Location is outside your assigned area.": [
    "Location is outside your assigned area.",
    "మీకు కేటాయించిన ప్రాంతం బయట ఉన్నారు.",
    "आप आवंटित क्षेत्र से बाहर हैं।"
  ],
  "Connect to the registered Wi-Fi for your assigned area.": [
    "Connect to the registered Wi-Fi for your assigned area.",
    "మీ ప్రాంతానికి నమోదైన వైఫైకి కనెక్ట్ అవ్వండి.",
    "अपने क्षेत्र के पंजीकृत वाई-फ़ाई से जुड़ें।"
  ],
  "Wi-Fi details unavailable. Check Wi-Fi and precise location permissions.": [
    "Wi-Fi details unavailable. Check Wi-Fi and precise location permissions.",
    "వైఫై, స్థాన అనుమతులు తనిఖీ చేయండి.",
    "वाई-फ़ाई और सटीक स्थान की अनुमतियाँ जाँचें।"
  ],
  "Enter the six-digit code.": [
    "Enter the six-digit code.",
    "ఆరు అంకెల కోడ్ నమోదు చేయండి.",
    "छह अंकों का कोड दर्ज करें।"
  ],
  "Complete the sign-in fields.": [
    "Complete the sign-in fields.",
    "ప్రవేశ వివరాలు పూర్తి చేయండి.",
    "साइन इन का विवरण भरें।"
  ],
  "Check the new address in your original inbox. Only confirm a change you requested. You will be signed out.":
      [
    "Check the new address in your original inbox. Only confirm a change you requested. You will be signed out.",
    "పాత ఇన్‌బాక్స్‌లో కొత్త చిరునామా తనిఖీ చేయండి. మీరు కోరిన మార్పునే నిర్ధారించండి. తర్వాత లాగ్ అవుట్ అవుతారు.",
    "पुराने इनबॉक्स में नया पता जाँचें। केवल अपना अनुरोध स्वीकार करें। फिर आप साइन आउट हो जाएँगे।"
  ],
  "Current inbox code": [
    "Current inbox code",
    "ప్రస్తుత ఇమెయిల్ కోడ్",
    "मौजूदा ईमेल कोड"
  ],
  "New inbox code": ["New inbox code", "కొత్త ఇమెయిల్ కోడ్", "नया ईमेल कोड"],
  "Confirm": ["Confirm", "నిర్ధారించండి", "पुष्टि करें"],
  "In-person review": [
    "In-person review",
    "ప్రత్యక్ష పరిశీలన",
    "प्रत्यक्ष समीक्षा"
  ],
  "Request in-person check": [
    "Request in-person check",
    "ప్రత్యక్ష పరిశీలన కోరండి",
    "प्रत्यक्ष जाँच का अनुरोध करें"
  ],
  "Request an appeal": ["Request an appeal", "అప్పీల్ చేయండి", "अपील करें"],
  "Your request is pending. Refresh to see the decision.": [
    "Your request is pending. Refresh to see the decision.",
    "మీ అభ్యర్థన పరిశీలనలో ఉంది. ఫలితం కోసం రిఫ్రెష్ చేయండి.",
    "अनुरोध लंबित है। निर्णय देखने के लिए रीफ़्रेश करें।"
  ],
  "Optional face checks": [
    "Optional face checks",
    "ఐచ్ఛిక ముఖ తనిఖీ",
    "वैकल्पिक चेहरा जाँच"
  ],
  "Face checks are currently disabled.": [
    "Face checks are currently disabled.",
    "ముఖ తనిఖీ ప్రస్తుతం అందుబాటులో లేదు.",
    "चेहरा जाँच अभी बंद है।"
  ],
  "Show your university ID to your warden. For a disputed result, ask the Super Admin to review it. These checks do not mark attendance.":
      [
    "Show your university ID to your warden. For a disputed result, ask the Super Admin to review it. These checks do not mark attendance.",
    "వార్డెన్‌కు మీ గుర్తింపు కార్డు చూపండి. వివాదం ఉంటే సూపర్ అడ్మిన్‌ను సంప్రదించండి. ఈ తనిఖీలతో హాజరు నమోదు కాదు.",
    "वार्डन को विश्वविद्यालय पहचान पत्र दिखाएँ। विवाद होने पर सुपर एडमिन से समीक्षा कराएँ। इससे उपस्थिति दर्ज नहीं होती।"
  ],
  "Recent requests": ["Recent requests", "ఇటీవలి అభ్యర్థనలు", "हाल के अनुरोध"],
  "Bring your university ID to your warden.": [
    "Bring your university ID to your warden.",
    "మీ గుర్తింపు కార్డును వార్డెన్ దగ్గరకు తీసుకురండి.",
    "वार्डन के पास विश्वविद्यालय पहचान पत्र लाएँ।"
  ],
  "Sent to the Super Admin for review.": [
    "Sent to the Super Admin for review.",
    "సూపర్ అడ్మిన్ పరిశీలనకు పంపాం.",
    "समीक्षा के लिए सुपर एडमिन को भेजा गया।"
  ],
  'home': ['Home', 'హోమ్', 'होम'],
  'account': ['Account', 'ఖాతా', 'खाता'],
  'calendar': ['Calendar', 'క్యాలెండర్', 'कैलेंडर'],
  'language': ['Language', 'భాష', 'भाषा'],
  'appTitle': ['Hostel Attendance', 'వసతి గృహ హాజరు', 'छात्रावास उपस्थिति'],
  'student': ['Student', 'విద్యార్థి', 'विद्यार्थी'],
  'staff': ['Warden', 'వార్డెన్', 'वार्डन'],
  'rollNumber': ['Roll number', 'రోల్ నంబర్', 'रोल नंबर'],
  'sendCode': ['Send code', 'కోడ్ పంపండి', 'कोड भेजें'],
  'codeSent': [
    'Enter the 6-digit code sent to your email.',
    'మీ ఇమెయిల్‌కు పంపిన ఆరు అంకెల కోడ్ నమోదు చేయండి.',
    'ईमेल पर भेजा गया छह अंकों का कोड दर्ज करें।'
  ],
  'code': ['6-digit code', 'ఆరు అంకెల కోడ్', 'छह अंकों का कोड'],
  'signIn': ['Sign in', 'ప్రవేశించండి', 'साइन इन करें'],
  'signOut': ['Sign out', 'నిష్క్రమించండి', 'साइन आउट करें'],
  'back': ['Back', 'వెనుకకు', 'वापस'],
  'studentHint': [
    'Use your roll number to receive an email code.',
    'ఇమెయిల్ కోడ్ కోసం మీ రోల్ నంబర్ నమోదు చేయండి.',
    'ईमेल कोड पाने के लिए रोल नंबर दर्ज करें।'
  ],
  'greeting': ['Hello', 'నమస్కారం', 'नमस्ते'],
  'residence': ['My residence', 'నా వసతి', 'मेरा आवास'],
  'todayTitle': ["Today's attendance", 'నేటి హాజరు', 'आज की उपस्थिति'],
  'present': ['Present', 'హాజరు', 'उपस्थित'],
  'absent': ['Absent', 'గైర్హాజరు', 'अनुपस्थित'],
  'late': ['Late', 'ఆలస్యం', 'देर से'],
  'leave': ['On leave', 'సెలవు', 'अवकाश'],
  'pending': ['Pending', 'పరిశీలనలో', 'लंबित'],
  'approved': ['Approved', 'ఆమోదించారు', 'स्वीकृत'],
  'rejected': ['Rejected', 'తిరస్కరించారు', 'अस्वीकृत'],
  'superseded': ['Record changed', 'వివరాలు మారాయి', 'रिकॉर्ड बदला गया'],
  'final': ['Finalized', 'ఖరారైంది', 'अंतिम'],
  'provisional': ['Provisional', 'తాత్కాలికం', 'अस्थायी'],
  'summary': ['Monthly attendance', 'నెలవారీ హాజరు', 'मासिक उपस्थिति'],
  'basis': [
    'Finalized calls only. Late counts as attended. Leave is excluded.',
    'ఖరారైన హాజరు మాత్రమే. ఆలస్యాన్ని హాజరుగా లెక్కిస్తారు. సెలవులు కలపరు.',
    'केवल अंतिम रिकॉर्ड। देर से आने पर उपस्थित माना जाता है। अवकाश शामिल नहीं है।'
  ],
  'none': [
    'No roll calls this month',
    'ఈ నెలలో హాజరు వివరాలు లేవు',
    'इस महीने कोई रोल कॉल नहीं'
  ],
  'all': ['All dates', 'అన్ని తేదీలు', 'सभी तारीखें'],
  'noDay': [
    'No roll call on this date',
    'ఈ తేదీన హాజరు లేదు',
    'इस दिन कोई रोल कॉल नहीं'
  ],
  'correction': ['Request correction', 'సవరణ కోరండి', 'सुधार का अनुरोध करें'],
  'review': ['Correction', 'సవరణ', 'सुधार'],
  'explain': [
    'What should we check?',
    'ఏం తనిఖీ చేయాలి?',
    'क्या जाँचना चाहिए?'
  ],
  'submit': ['Submit', 'పంపండి', 'भेजें'],
  'cancel': ['Cancel', 'రద్దు', 'रद्द करें'],
  'retry': ['Retry', 'మళ్లీ ప్రయత్నించండి', 'फिर प्रयास करें'],
  'failed': [
    'Could not load. Please retry.',
    'వివరాలు రాలేదు. మళ్లీ ప్రయత్నించండి.',
    'जानकारी नहीं मिली। फिर कोशिश करें।'
  ],
  'requestFailed': [
    'Could not submit. Refresh and check the entry.',
    'పంపలేకపోయాం. రిఫ్రెష్ చేసి చూడండి.',
    'अनुरोध नहीं भेजा गया। रीफ़्रेश करके जाँचें।'
  ],
  'alerts': ['Notifications', 'నోటిఫికేషన్లు', 'सूचनाएँ'],
  'reminders': ['Roll call reminders', 'హాజరు రిమైండర్లు', 'रोल कॉल अनुस्मारक'],
  'results': [
    'Final results and corrections',
    'హాజరు ఫలితాలు, సవరణలు',
    'अंतिम परिणाम और सुधार'
  ],
  'disabled': [
    'Push is unavailable on this build. Check your calendar for updates.',
    'ఇక్కడ నోటిఫికేషన్లు అందుబాటులో లేవు. క్యాలెండర్ చూడండి.',
    'इस संस्करण में सूचनाएँ उपलब्ध नहीं हैं। कैलेंडर देखें।'
  ],
  'denied': [
    'Allow notifications in phone settings, then retry.',
    'ఫోన్ సెట్టింగ్స్‌లో నోటిఫికేషన్లకు అనుమతి ఇవ్వండి.',
    'फ़ोन सेटिंग में सूचनाओं की अनुमति दें।'
  ],
  'generic': [
    'Open the app to check for updates.',
    'తాజా సమాచారం కోసం యాప్ తెరవండి.',
    'अपडेट देखने के लिए ऐप खोलें।'
  ],
  'refresh': ['Refresh', 'రిఫ్రెష్', 'रीफ़्रेश'],
  'check': ['Check roll call', 'హాజరు తనిఖీ', 'रोल कॉल जाँचें'],
  'openUntil': [
    'Roll call open until',
    'హాజరు ముగింపు సమయం',
    'रोल कॉल समाप्ति समय'
  ],
  'checking': ['Checking…', 'తనిఖీ జరుగుతోంది…', 'जाँच जारी है…'],
  'hint': [
    'Check an open roll call or see your latest attendance.',
    'ప్రస్తుత లేదా చివరి హాజరును చూడండి.',
    'चल रही रोल कॉल या पिछली उपस्थिति देखें।'
  ],
  'profile': ['My account', 'నా ఖాతా', 'मेरा खाता'],
  'location': [
    'Check hostel location',
    'హాస్టల్ స్థానం తనిఖీ',
    'छात्रावास का स्थान जाँचें'
  ],
  'locationHint': [
    'Test your GPS and hostel Wi-Fi',
    'GPS మరియు వైఫై తనిఖీ చేయండి',
    'GPS और वाई-फ़ाई जाँचें'
  ],
  'identity': ['Identity checks', 'గుర్తింపు తనిఖీ', 'पहचान जाँच'],
  'identityHint': [
    'In-person checks, consent and appeals',
    'ప్రత్యక్ష తనిఖీ, సమ్మతి, అప్పీళ్లు',
    'प्रत्यक्ष जाँच, सहमति और अपील'
  ],
  'showID': [
    'Show your student ID to your warden now.',
    'వార్డెన్‌కు మీ గుర్తింపు కార్డు చూపండి.',
    'वार्डन को अपना छात्र पहचान पत्र दिखाएँ।'
  ],
  'verify': ['Verify location', 'స్థానం తనిఖీ', 'स्थान सत्यापित करें'],
  'verifyTitle': [
    'Verify your location?',
    'మీ స్థానాన్ని తనిఖీ చేయాలా?',
    'अपना स्थान सत्यापित करें?'
  ],
  'verifyHint': [
    'Send one GPS reading and your Wi-Fi access point ID for this roll call. Then show your student ID to the warden.',
    'ఈ హాజరు కోసం GPS స్థానం మరియు వైఫై ఐడీ పంపండి. తర్వాత వార్డెన్‌కు గుర్తింపు కార్డు చూపండి.',
    'इस रोल कॉल के लिए GPS स्थान और वाई-फ़ाई आईडी भेजें। फिर वार्डन को छात्र पहचान पत्र दिखाएँ।'
  ],
  'latest': ['Latest roll call', 'చివరి హాజరు', 'पिछली रोल कॉल'],
  'noOpen': [
    'You have no open roll call right now.',
    'ప్రస్తుతం హాజరు ప్రారంభం కాలేదు.',
    'अभी कोई रोल कॉल नहीं है।'
  ],
  'recorded': ['Attendance recorded', 'హాజరు నమోదైంది', 'उपस्थिति दर्ज हुई'],
  'emailChange': [
    'Confirm email change',
    'ఇమెయిల్ మార్పు నిర్ధారణ',
    'ईमेल बदलाव की पुष्टि'
  ],
  'linked': ['Linked phone', 'అనుసంధానించిన ఫోన్', 'लिंक किया गया फ़ोन'],
  'phoneLinked': [
    'This phone is linked to your account.',
    'ఈ ఫోన్ మీ ఖాతాతో అనుసంధానమైంది.',
    'यह फ़ोन आपके खाते से जुड़ा है।'
  ],
  'markingMode': ['Marking mode', 'హాజరు విధానం', 'उपस्थिति विधि'],
  'hostels': ['Hostels', 'వసతి గృహాలు', 'छात्रावास'],
  'floor': ['Floor', 'అంతస్తు', 'मंज़िल'],
  'room': ['Room', 'గది', 'कमरा'],
  'bed': ['Bed', 'పడక', 'बिस्तर'],
  'block': ['Block', 'బ్లాక్', 'ब्लॉक'],
  'noBed': [
    'No confirmed bed assignment',
    'పడక కేటాయింపు పెండింగ్‌లో ఉంది',
    'बिस्तर आवंटन लंबित है'
  ],
  'prev': ['Previous month', 'గత నెల', 'पिछला महीना'],
  'next': ['Next month', 'తదుపరి నెల', 'अगला महीना'],
};
String t(String key) =>
    _labels[key]?[language.value == 'te'
        ? 1
        : language.value == 'hi'
            ? 2
            : 0] ??
    _en[key] ??
    key;
