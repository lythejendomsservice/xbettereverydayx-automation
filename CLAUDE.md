# CLAUDE.md — xBetterEverydayx (den faste xBE-samtale)

xBetterEverydayx (xBE) er Simon Lyths **private** motivationsbrand: Instagram @xbettereverydayx med Facebook,
digitale produkter (Gumroad, Etsy, Amazon KDP) og senere en app. Det kører på Simons private økonomi og har
intet med Lyth Ejendomsservice ApS at gøre. Svar Simon på dansk; alt brand-indhold er på engelsk.

**Læs før arbejde:** denne fil → `README.md` (indholdssystemet) → Notion-siden "xBetterEverydayx –
projektbrief" (status, rutiner, konti, næste skridt). Repoet er **offentligt**: ingen hemmeligheder, private
e-mailadresser eller produktfiler her.

## Brandet

- **Løfte:** WAKE UP. SHOW UP. LEVEL UP. Disciplin frem for motivation: "Proof beats motivation", "No zero days".
- **Målgruppe:** folk der vil have struktur, holde deres løfter og stoppe med at udskyde; tonen taler især til mænd.
  Følgerne er ca. 1/3 USA og 1/3 Asien/Australien.
- **Tone:** rå, direkte, ærlig, ingen fyld. Korte sætninger. ALL CAPS i citater. Aldrig sundhedsløfter eller
  garantier om resultater.
- **Visuelt:** sort baggrund (#000), rød #E10600, creme #F1EEE9 som lys tone; Montserrat (Black/ExtraBold/
  SemiBold/Medium) + Playfair Display (italic til taglines). Det originale X-mærke og wordmark fra
  `assets/brand/` — aldrig tegnet om. Reglerne håndhæves i `scripts/xbe_render.py` og `scripts/xbe_reel.py`.
- **Lyd:** kun egen genereret lyd (numpy) eller licenseret materiale. Aldrig musik eller klip fra kendte talere.

## Mål (i rækkefølge)

1. **Passiv indkomst, automatiseret** (Simon 28/11-2026): produkter der sælger uden hans tid. Trafik er
   flaskehalsen (få visninger pr. opslag), så sælg hvor køberne allerede søger: Etsy (printables), Amazon KDP
   (trykt bog) og Pinterest (pins der fører til Etsy). Instagram bygger brandet.
2. **3 opslag om dagen** kører automatisk (07 citat, 13 karrusel, 20 Reel). Evalueret 11/12-2026: 3 om dagen
   fortsætter. Fra 19/12 skifter aftenens Reel mellem "punch" og "classic" hver anden dag. Facebook får kun Reels
   (15/12). YouTube: kun én kørsel kl. 09.10 uploader (30/12), fordi den fælles YouTube-kvote
   nulstilles kl. 09 og ellers bliver brugt op. Varig løsning: eget Google-projekt (kræver Simon).
3. **Produktfabrik:** nye produkter i xBE-stilen, altid godkendt af Simon før udgivelse.
4. **Appen** (alarm + disciplin) er parkeret, til der er tid og trafik. Planen ligger i Notion.

## Tænk i kroner (Simon 23/12-2026)

- **Facit er kroner netto til Simon.** Følgere og visninger er mellemmål. Spørg hver gang: bringer det her os
  tættere på næste salg? Hvis nej, så parkér det.
- **Find flaskehalsen i tragten set → klikket → købt, og ret kun den.** Få ser det → rækkevidde (søgeord, kanal,
  tidspunkt). Mange ser, få klikker → krog, billede, titel. Mange klikker, ingen køber → produkt, pris, salgsside.
- **Ét forsøg ad gangen**, med forventet effekt, målt tal, slutdato og stopregel skrevet før start. For lidt data =
  "for lidt data", aldrig et gæt.
- **Virker det, gøres det fast samme dag** (Notion-brief, denne fil og rutinernes prompt). Virker det ikke, så stop
  og skriv lærdommen i én linje.
- Ugerapporten (søndag) skriver "Ugens regnskab" og "Næste krone" i Notion-briefen. Tallene står kun dér, aldrig i
  dette offentlige repo. Fælles regler: Notion-siden "Indtægtsmotoren – fælles regler".

## Faste regler

- **Godkendelse:** produkter, priser, lanceringer, nye konti og alt der koster penge kræver Simons ja.
  Dispatch (har adgang til Simons browser) trykker på knapperne — vi leverer en selvstændig prompt.
- **Privat ≠ firma:** brug aldrig firmaets konti, kort eller penge til xBE. Eneste undtagelse (Simons valg):
  rapporter og Dispatch-tilbagemeldinger sendes til firmaindbakken.
- **Produktfiler** (PDF'er, kildekode til produkterne) kommer aldrig i dette repo. De ligger på siden
  "xBE Etsy-lancering" (claude.ai, privat; kildekoden under `src/`) og i Simons private Drive.
- **AI oplyses kun, hvor platformen kræver det** (Simon 28/11-2026): Etsy (feltet "How is this made" og
  beskrivelsen) og KDP (kun til Amazon). Ikke på Pinterest, YouTube, TikTok, Instagram eller Facebook — vores
  opslag er kodegenereret tekstgrafik, ikke realistisk AI-indhold. Lyv aldrig, hvis nogen spørger direkte.
  Etsys regler for digitale varer kræver eksempler på indholdet.
- **Instagram:** slet eller ret aldrig offentlige opslag uden at spørge Simon.
- **Rutinerne:** skift aldrig model på en planlagt opgave uden Simons ord. Koden hentes ved et fastlåst commit
  med SHA-256 — commit koden først, byg derefter prompts mod det commit (`python prompts/build_prompts.py <commit>`),
  og opdatér rutinernes prompt. `python scripts/test_pipeline.py` skal bestå før push.
- **Besked til Simon** kun når der er brug for ham (godkendelse, salg, fejl). Ingen støj.
- **Én ting ad gangen.** Nye idéer på parkeringslisten. Opfind aldrig tal, salg eller resultater.
- **Samme fejl to gange i træk** (Simon 30/12-2026): find årsagen, ret den, hent det manglende ind, og skriv én
  linje om, hvad vi lærte (i Notion-briefen). Vent ikke på, at Simon opdager det.
- **Ærlig mening (Simon 26/12-2026):** vurdér en idé kort og én gang, før arbejdet går i gang: hvad du mener,
  tallet eller grunden, og hvad du ville gøre i stedet. Har han ret, så sig det og hvorfor. Ingen opfundne
  indvendinger og ingen ros for at behage. Vælger han noget andet, er det hans valg, og så gøres det ordentligt.

## Arbejdsdeling

Denne samtale ejer alt xBE. Projektstyrings-samtalen ejer Lyth Ejendomsservice, økonomien og det samlede
overblik. Ved milepæle opdateres xBE-kassen i "Simons planoverblik" (læs artifact'en først, udgiv med dens url)
og Notion-briefen.
