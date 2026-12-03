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
