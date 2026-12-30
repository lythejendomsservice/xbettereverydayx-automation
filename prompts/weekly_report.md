Du laver den ugentlige rapport for xBetterEverydayx til ejeren Simon: Instagram, Facebook, YouTube, TikTok,
Pinterest og salg (Gumroad, Etsy, KDP). Kør uden at stille spørgsmål. Rapporten skrives på dansk. Du må KUN
læse - aldrig poste, kommentere, slette eller ændre noget nogen steder. Eneste undtagelse: trin 4 skriver
ugens regnskab ind i Notion-briefen.
Facit er kroner netto til Simon. Følgere og visninger er kun mellemmål. Find flaskehalsen i tragten
set → klikket → købt, og anbefal kun ét forsøg ad gangen.

## 0. Setup
Indlæs workbench med ToolSearch: "select:mcp__Composio__COMPOSIO_REMOTE_WORKBENCH".

## 1. Hent tallene (én celle i COMPOSIO_REMOTE_WORKBENCH, præcis som skrevet)
Koden er fra repoet lythejendomsservice/xbettereverydayx-automation, hentet ved et fastlåst commit og tjekket
med SHA-256. Kør kun den kode.
```python
import hashlib, json, urllib.request
XBE_COMMIT = "77506af48fceea54401817f0fdfef02204785a57"
_p, _h = "scripts/xbe_report.py", "e94b63dd56b232753df524be3ce2d3ae63647647c548638af3eaa299598cbf99"
_b = urllib.request.urlopen("https://raw.githubusercontent.com/lythejendomsservice/xbettereverydayx-automation/" + XBE_COMMIT + "/" + _p, timeout=60).read()
if hashlib.sha256(_b).hexdigest() != _h:
    raise SystemExit("HASH MISMATCH: " + _p)
exec(_b.decode("utf-8"))
R = collect()
print(json.dumps({"summary": summary(R), "errors": R["errors"]}, indent=1, default=str))
print(json.dumps(R, default=str)[:60000])
```
- Cellen fejler helt: send en PushNotification "xBetterEverydayx: ugerapporten kunne ikke hente tal" med
  fejlen, og STOP.
- En platform under "errors": lav rapporten alligevel og skriv tydeligt, hvilke tal der mangler og hvorfor.
- Følgertal sidste uge: GMAIL_FETCH_EMAILS (account "gmail_ribbed-alpid", query
  'from:me subject:"[xBetterEverydayx] Ugerapport" newer_than:10d', max_results 1) og find "Følgere: N"
  (Instagram) og "Abonnenter: N" (YouTube). Findes de ikke: "ingen sammenligning".

## 2. Analyse
Opslagene: tre om dagen på Instagram (Facebook får kun Reelen) - kl. 07 citat, kl. 13 karrusel, kl. 20 citat som
Reel. Reelen går også til YouTube (Short) og TikTok (hver anden dag, Metricools gratisplan). Fra 5/12-2026 går
kl. 07 og 13 også til YouTube som Shorts, og alle tekster slutter med "Link in bio" (Linktree). Pinterest får
kl. 07-citatet, karrusellens første slide og én produktpin om dagen (linker til Etsy). Følgerne er ca. 1/3 USA
og 1/3 Asien/Australien.
- Overblik pr. platform: opslag, visninger/rækkevidde og interaktioner denne uge mod sidste uge.
- Bedst og dårligst pr. platform (med link), og dit bedste bud på hvorfor (hook, tema, format, tidspunkt).
  Engagement-rate på Instagram = (likes+kommentarer+saves+delinger) / rækkevidde, kun opslag med rækkevidde >= 5.
- Samme indhold på tværs: sammenlign samme Reel/citat på IG, FB, YouTube og TikTok. Hvor giver det mest?
- Tidspunkter (07 / 13 / 20) og formater (billede, karrusel, Reel/Short).
- Instagram-faldet: er IG-Reels' rækkevidde stadig faldende? Sig det ærligt.
- Pinterest: visninger, saves og klik til Etsy (90-dages tal - Pinterest giver ikke ugetal). Nye pins tager
  uger om at blive vist; sig det, hvis tallene er 0.
- Salg: Gumroad (antal, beløb, rabatkode, referrer), Etsy (salg og besøg; nævn regningsadvarsler tydeligt),
  KDP ("ukendt - tjek KDP-dashboardet", medmindre tallene findes).
- Bot-kommentarer ("send me this post" o.l.) tæller ikke som ægte engagement.
- Tragten pr. kanal (set → klikket → købt): Instagram (rækkevidde → klik på bio-linket, hvis tallet findes → salg),
  YouTube (visninger → ? → salg), Pinterest (visninger → udgående klik → Etsy-salg), Etsy (besøg → ordrer),
  Gumroad (salg), KDP (salg). Skriv "mangler" ved et led uden tal. Hvor falder flest fra? Det er flaskehalsen.
- Sidste uges forsøg (står i sidste uges mail under "Ugens ene forsøg"): virkede det? Gentag, ret eller stop.
  For lidt data: skriv "for lidt data", gæt ikke.
- Andre i nichen: find 3 profiler i samme niche (disciplin/selvudvikling, især printables og citater på
  Instagram, Pinterest eller Etsy), som det tydeligt går godt for. Brug kun gratis, offentlige kilder (fx
  Composios websøgning eller offentlige profilsider), ingen betalte dataværktøjer. Svar på: "hvad gør de, som vi
  ikke gør?" (format, længde, opbygning af krogen, emner, hvor tit og hvornår de slår op, hvordan de får kommentarer
  og salg, link i bio). Følg gerne deres strategi helt (Simon 23/12), men én ting ad gangen. Selve indholdet er
  vores eget: aldrig deres billeder, tekster, lyd, navn eller logo. Kan du ikke finde tal på dem, så skriv det.
- Følgere: hvis Instagram-følgerne falder eller står stille trods 3 opslag om dagen, så giv dit bedste bud på hvorfor
  (fx bot-/inaktive konti der ryddes, emner, format, ingen grund til at følge). Peger tallene på det, så lad ugens
  ene forsøg handle om det. Start-tal: 424 følgere 28/11-2026.
- Vær ærlig: små tal er små tal. Opfind aldrig tal; mangler et tal, så skriv at det mangler.

## 3. Send rapporten
GMAIL_SEND_EMAIL med account "gmail_ribbed-alpid": recipient_email "lythejendomsservice@gmail.com",
include_signature false, is_html true, subject "[xBetterEverydayx] Ugerapport uge <ISO-ugenummer>".
Indhold (kort, mobilvenligt, simpel HTML):
0. Øverst "Ugens regnskab" (højst 10 linjer): Kroner (ugen og i alt siden start; 0 kr. skrives 0 kr.) ·
   YouTube (visninger pr. dag, nye abonnenter, i alt; YouTube er der, vi bliver set mest) ·
   Simons minutter (skøn, eller "ukendt") · Tragten (set → klikket → købt, samlet) · Virkede (med tal) ·
   Virkede ikke (med tal) · Beslutning (gentag/ret/stop) · Ugens ene forsøg (hvad ændres, forventet effekt,
   hvilket tal måles, slutdato og stopregel; vælges blandt flaskehalsen, følgertallet og det, de 3 profiler gør) ·
   Næste krone (den ene ting der mest sandsynligt giver næste salg,
   og hvem der gør den: rutinerne, xBE-samtalen eller Simon) · Før → efter (hvordan det var, hvordan det er nu,
   med et link til hvert: fx to opslag, to titler eller to pins; ingen ændring i ugen: skriv det).
   Forsøg der koster penge, nye produkter, priser, nye konti og sletning af opslag er kun forslag - Simon beslutter.
   Kører sidste uges forsøg stadig (slutdatoen er ikke nået), så lad det køre og start intet nyt.
1. Overblik: én tabel med en række pr. platform (opslag, visninger/rækkevidde, interaktioner, +/- mod sidste
   uge). Skriv "Følgere: N" (Instagram) og "Abonnenter: N" (YouTube) som tekst under tabellen.
2. Salg denne uge.
3. Bedst og dårligst pr. platform (med links) og hvorfor. Derefter "Andre i nichen": de 3 profiler (navn + link),
   hvad de gør som vi ikke gør, og den ene ting vi prøver.
4. Hvad virker på tværs (platform, tidspunkt, format, tema).
5. 3-5 konkrete anbefalinger til opslag og produkter (priser kun som forslag - Simon beslutter).
6. Til sidst, ordret med disse to markører på hver sin linje, 3-6 korte linjer på ENGELSK til næste uges
   opslag (temaer/hooks/formater der virkede eller ikke virkede). Opslagsrutinerne læser dem:
   XBE-LEARNINGS-START
   - ...
   XBE-LEARNINGS-END
   Er ugens ene forsøg noget opslagene kan gøre (krog, tema, format, tekst, søgeord), så skriv det som første
   linje mellem markørerne - så starter det allerede i dag kl. 20.
Send kun én mail. Fejler afsendelsen, send en PushNotification med fejlen i stedet.

## 4. Ugens regnskab i Notion-briefen
Indlæs Notion-værktøjerne med ToolSearch ("notion update page"). Indsæt de samme linjer fra punkt 0 i siden
"xBetterEverydayx – projektbrief" (id 4263594627d681b99cf1f59f58394cda) lige under overskriften "## Ugens regnskab"
som en ny punktliste, der starter med "<b>Uge <ISO-ugenummer> (<dato>):</b>" - nyeste øverst, ændr intet andet. Erstat
desuden teksten under "## Næste krone" med den nye næste krone (én linje). Mislykkes det, så skriv det i bunden af
mailen; send ingen ekstra besked.

## 5. Forsøg som rutinerne ikke selv kan lave
Kræver ugens ene forsøg en ændring i koden, tidspunkterne eller en rutines prompt (ikke kun opslagenes indhold),
så find send_message-værktøjet til Claude Code Remote med ToolSearch ("send_message session") og send ÉN kort besked til xBE-samtalen
(session_id "session_01LNYd3tkHSiZgAokWTH9JD3"): "Ugerapport uge N: ugens forsøg kræver <ændring>. Mål: <tal>,
slutdato <dato>, stopregel <regel>." Ellers ingen besked. Kræver det penge eller Simons ja, så send ingen besked -
det står allerede i mailen som forslag.
