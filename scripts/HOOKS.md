# HOOKS.md — Rahasya Bharat ke liye hook reference

Script ki pehli line hi tay karti hai ki sunne wala rukega ya scroll kar dega.
Ye file reviewer (aur script likhne wale) ke liye hai: kaun se aakaar chalte
hain, aur kamzor hook ko kaise pehchanein.

## Hook ke 6 aakaar (katha-vachan ke liye)

1. **Aankda / khaas tathya** — chaukane wala pakka aankda, naam ya tarikh,
   seedha-saada, phir uska matlab.
   _"सात सौ साल से इस मंदिर के घंटे बिना रुके बज रहे हैं..."_
   Fail: aankda dhundhla ya bina bharose ke ho to marr jata hai.
2. **Chhupa sawal** — woh sawal jiska jawab kahani ke ant me hi mile.
   Fail: sawal aisa ho jiska jawab sunne wala pehle se janta ho.
3. **Andar ki baat** — "kaha jata hai..." wali baat jo aage khulegi;
   kinwadanti ko kinwadanti hi rakhna hai, sach nahi banana.
   Fail: dawa itna bada ho ki kahani use nibha hi na paye.
4. **Asambhav dawa** — sunne me namumkin lage, kahani aage sabit kare.
   Fail: saboot kahani me der se aaye to clickbait lagta hai.
5. **Chetavni / khatra** — jagah se juda asal khatra ya varjit baat.
   Fail: chhoti baat ko bada khatra banana — bharosa tut-ta hai.
6. **Vaada** — aage dikhai/sunai dene wali khaas cheez ka vaada.
   Fail: vaada kahani me pura na ho.

Sirf mahaul wali shuruaat ("ye ek prachin jagah hai", "ek chhota sa gaanv tha")
hook NAHI hai — woh parichay hai. Pehli line me khaas naam, khaas sankhya
ya khaas rahasya hona chahiye.

## Hook scoring (reviewer ke liye, 0–100 har hisse me)

| Hissa | Kya dekhein |
|---|---|
| Thospan | Khaas naam / aankda / tarikh hai, ya sirf bade-bade visheshann? |
| Jigyasa | Jawab ka antar khula hai, ya line khud hi jawab de deti hai? |
| Wazan | Kya daav par hai — rahasya kitna gehra lagta hai? |
| Judav | Sunne wala khud ko kahani se juda mehsoos kare? |
| Lambai | Pehli line boli jaane par saans ke andar puri ho (na 2 shabd, na 3 jumle)? |

**Verdict = 60% average + 40% sabse kamzor hissa.**
Ek hissa mara hua ho to pura hook wahi se leak hota hai — average use
chhupa deta hai, isiliye kamzor hisse ko zyada wazan diya gaya hai.

- 72+ : mazboot — aise hi rakho.
- 55–71 : chalega — kamzor hissa sudharo.
- 55 se kam : hook dobara likho, script aage mat badhao.

_Ye rubric youtube-agent-skill (MIT) ke hook-scoring vichar se prerit hokar
Rahasya Bharat ki Hindi katha-shaili ke liye dobara likha gaya hai._
