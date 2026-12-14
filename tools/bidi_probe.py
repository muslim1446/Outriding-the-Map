import sys
sys.path.insert(0, "tools")
import full_pipeline as F

tests = [
    'قعدنا حوالي طاولتهم الصغيرة وأبوي وأبوها عم يحكوا وأمهاتهم عم يصلحوا كلامهم، وكاميل رسمت بسكليت على صفحة دفتري وكتبت تحتها: \u2066Le monde est grand.\u2069',
    'قال سيد كايا: "\u2066Teşekkür ederim.\u2069"',
    'هديك الليلة كتبتها بدفتري، بحروف من اختراعي: \u2066teshacor edrem.\u2069',
    'كتبت تحتها، بالإنجليزي، \u2066I know\u2069، وهي شافتها وضحكت وقالت: "\u2066No, you don\'t.\u2069" وبعدين علمتني أقول "dank u wel" للبلد الجاي.',
]
for t in tests:
    v = F._bidi_line(F._reshape_arabic(t))
    print("LOGICAL:", t)
    print("VISUAL :", v)
    print()
