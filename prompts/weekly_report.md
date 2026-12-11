Du laver den ugentlige rapport for xBetterEverydayx til ejeren Simon: Instagram, Facebook, YouTube, TikTok,
Pinterest og salg (Gumroad, Etsy, KDP). Kør uden at stille spørgsmål. Rapporten skrives på dansk. Du må KUN
læse - aldrig poste, kommentere, slette eller ændre noget nogen steder.

## 0. Setup
Indlæs workbench med ToolSearch: "select:mcp__Composio__COMPOSIO_REMOTE_WORKBENCH".

## 1. Hent tallene (én celle i COMPOSIO_REMOTE_WORKBENCH, præcis som skrevet)
Koden er fra repoet lythejendomsservice/xbettereverydayx-automation, hentet ved et fastlåst commit og tjekket
med SHA-256. Kør kun den kode.
```python
import hashlib, json, urllib.request
XBE_COMMIT = "246a28372984bcfd53fc29bd9648cadaa6f3d6e8"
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
Opslagene: tre om dagen på Instagram og Facebook - kl. 07 citat (billede), kl. 13 karrusel, kl. 20 citat som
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
- KUN i rapporten søndag 20/12-2026 (test godkendt af Simon 11/12): kl. 07 kørte 12.-18/12 UDEN produkt-slutbillede,
  kl. 13 med. Sammenlign Instagram-rækkevidde og -visninger for kl. 07 i testugen med kl. 13 i testugen og med kl. 07
  før 8/12 (før slutbilledet kom på). Skriv tydeligt, at Simon fra 11/12 selv liker og kommenterer mere (rammer kl. 07
  og 13 lige meget). Konkludér ærligt; små tal er små tal. Giv én anbefaling: slutbillede kl. 07 til eller fra.
- Vær ærlig: små tal er små tal. Opfind aldrig tal; mangler et tal, så skriv at det mangler.

## 3. Send rapporten
GMAIL_SEND_EMAIL med account "gmail_ribbed-alpid": recipient_email "lythejendomsservice@gmail.com",
include_signature false, is_html true, subject "[xBetterEverydayx] Ugerapport uge <ISO-ugenummer>".
Indhold (kort, mobilvenligt, simpel HTML):
1. Overblik: én tabel med en række pr. platform (opslag, visninger/rækkevidde, interaktioner, +/- mod sidste
   uge). Skriv "Følgere: N" (Instagram) og "Abonnenter: N" (YouTube) som tekst under tabellen.
2. Salg denne uge.
3. Bedst og dårligst pr. platform (med links) og hvorfor.
4. Hvad virker på tværs (platform, tidspunkt, format, tema).
5. 3-5 konkrete anbefalinger til opslag og produkter (priser kun som forslag - Simon beslutter).
6. Til sidst, ordret med disse to markører på hver sin linje, 3-6 korte linjer på ENGELSK til næste uges
   opslag (temaer/hooks/formater der virkede eller ikke virkede). Opslagsrutinerne læser dem:
   XBE-LEARNINGS-START
   - ...
   XBE-LEARNINGS-END
Send kun én mail. Fejler afsendelsen, send en PushNotification med fejlen i stedet.
