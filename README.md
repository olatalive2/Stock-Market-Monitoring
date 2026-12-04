# Stock Market Monitoring

Agent που παρακολουθεί μετοχές (ΗΠΑ + Χρηματιστήριο Αθηνών) με **αποκλειστικά δωρεάν πηγές**:
Yahoo chart API (τιμές/όγκοι), SEC EDGAR (8-K, 13D, Form 4, tender offers), Google News RSS (ειδήσεις).

Βγάζει briefing: top άνοδοι/πτώσεις, απότομες κινήσεις, αιφνίδιος όγκος, RSI, ειδήσεις εξαγοράς/κινδύνου,
και ειδοποιήσεις 🚨 στο Telegram.

> Ενημερωτικό εργαλείο. Όχι επενδυτική συμβουλή. Τα δωρεάν δεδομένα έχουν καθυστέρηση.

## Τρέξιμο τοπικά
```bash
pip install -r requirements.txt
python agent.py            # εκτύπωση briefing
python agent.py --send     # + αποστολή στο Telegram (αν υπάρχουν τα env)
```

## Ρυθμίσεις
`config.json`: watchlist, όρια (big_move_pct, volume_spike_x, RSI), λέξεις-κλειδιά ειδήσεων.

## Αυτόματο τρέξιμο (GitHub Actions)
Workflow: `.github/workflows/briefing.yml` — καθημερινά Δευτ–Παρ πριν ανοίξει η Αθήνα και μετά το κλείσιμο των ΗΠΑ.
Μπορείς να το τρέξεις και χειροκίνητα: Actions → Briefing → Run workflow.
Το briefing φαίνεται πάντα στο **Job summary** του run, ακόμα κι αν δεν έχει στηθεί Telegram.

### Telegram (προαιρετικό, δωρεάν)
1. Telegram → @BotFather → `/newbot` → πάρε το token.
2. Στείλε μήνυμα στο bot σου, άνοιξε `https://api.telegram.org/bot<TOKEN>/getUpdates` και πάρε το `chat.id`.
3. Repo → Settings → Secrets and variables → Actions → New repository secret:
   `TELEGRAM_BOT_TOKEN` και `TELEGRAM_CHAT_ID`.

## Φάση 2: LLM + Score
- **Ανάλυση ειδήσεων με Gemini (δωρεάν tier):** ένα μόνο request για όλη τη watchlist. Βγάζει sentiment (-2..2), τύπο γεγονότος
  (φήμες εξαγοράς, αποτελέσματα, νομικά, αναλυτές...), επίπεδο ρίσκου και περίληψη στα ελληνικά.
  Χρησιμοποιεί **μόνο τους τίτλους** ειδήσεων. Αν λείπει το key ή αποτύχει το request, πέφτει σε λέξεις-κλειδιά.
  1. https://aistudio.google.com/app/apikey → Create API key (δωρεάν, χωρίς κάρτα)
  2. Repo → Settings → Secrets and variables → Actions → `GEMINI_API_KEY`
  (προαιρετικά: `GEMINI_MODEL` για άλλο μοντέλο)
- **Score 0-100** (`score.py`): τάση, momentum 20 ημερών, RSI, όγκος, ειδήσεις, SEC σήματα εξαγοράς.
  Είναι δείκτης **προσοχής**, όχι σήμα αγοράς/πώλησης.
- Tests: `python -m unittest discover -s tests` (τρέχουν και πριν από κάθε briefing στο Actions).

## Συχνό σκανάρισμα (Scan)
`scan.py` + `.github/workflows/scan.yml`: κάθε ~15' όσο είναι ανοιχτή η αγορά (US 9:30-16:00 NY, Αθήνα 10:00-17:20), ~86 σύμβολα σε ~20".
- **Φθηνό βήμα:** μόνο τιμές/όγκοι. Δεν καλεί LLM.
- **Βαθύ βήμα:** μόνο για *νέους* υποψήφιους (breakout 🚀, dip 🛒, spike 📈, drop 📉, όγκος 🔊): ειδήσεις + SEC + ένα batched LLM call + alert.
- Δεν ξαναστέλνει το ίδιο setup για την ίδια μετοχή την ίδια μέρα (state μέσω Actions cache).
- Η λίστα σκαναρίσματος: `scan_universe` στο `config.json`. Χειροκίνητα: `python scan.py --force`.
- Κόστος σε Actions minutes (private repo, Free plan = 2000 λεπτά/μήνα): ~1 λεπτό/τρέξιμο, ~1.200-1.300 λεπτά/μήνα συνολικά.

## Radar γεγονότων ανά εταιρεία (`events.py`)
Κάθε 2 ώρες (Δευ-Παρ) για όλη τη λίστα:
- **SEC 8-K με επίσημους κωδικούς** (US): 🚨 critical = 1.03 πτώχευση, 3.01 διαγραφή, 4.02 restatement, 2.04 επίσπευση χρεών, 5.01 αλλαγή ελέγχου.
  📄 important = 1.01 νέα συμφωνία, 1.02 λήξη συμφωνίας, 2.01 εξαγορά/πώληση, 2.02 αποτελέσματα, 2.05 αναδιάρθρωση, 2.06 απομείωση, 3.02 αραίωση, 5.02 στελέχη, 1.05 κυβερνοεπίθεση.
- **Ειδήσεις** (US + Αθήνα): με Gemini ταξινομούνται (πτώχευση, απάτη, εξαγορά/φήμη, νομικά, απολύσεις...) και στέλνονται μόνο τα σημαντικά.
  Χωρίς LLM: μόνο ισχυρές φράσεις (bankruptcy, "to acquire", investigation...).
- Μόνο **νέα** γεγονότα (dedupe 7 ημερών), μέγιστο 15 ανά alert, με τα πιο σοβαρά πρώτα.

## Φάση 3: θεμελιώδη + backtest
- `fundamentals.py`: ετήσια στοιχεία από SEC XBRL (δωρεάν, επίσημα, μόνο ΗΠΑ): αύξηση εσόδων, περιθώριο κέρδους, χρέος/ίδια κεφάλαια,
  P/E, ταμειακή μετατροπή, με σημαίες (ζημιογόνα, υψηλό χρέος, ακριβή αποτίμηση). Προσαρμόζουν ελαφρά το score (±12).
  Είναι δεδομένα **έως ενός έτους**: πλαίσιο, όχι timing. Για τράπεζες το χρέος/ίδια κεφάλαια δεν είναι ουσιαστικό.
- `backtest.py` (workflow *Backtest*, χειροκίνητο): αξιολογεί τα setups του scanner σε ~5 έτη. Αποτελέσματα στο Job summary.
