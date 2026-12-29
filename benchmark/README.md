# Benchmark

Esecuzioni reali con Claude Code 2.1.358, 29 dicembre 2026. Costi a listino riportati dalla CLI.

Sette task in italiano sullo stesso piccolo progetto Python (`project/`), uno dopo l'altro: refuso, CSS, nuovo metodo, estrazione di un helper, bug nei report, SQL injection, race condition. Ogni setup è stato ripetuto 3 volte. L'esito è deciso da controlli nascosti (`checks.py`), che il modello non vede e che falliscono tutti sul progetto di partenza. IMR conosce solo la suite visibile (`python3 -m unittest -q`).

- `opus`, `sonnet`, `haiku`: una sessione Claude Code normale con quel modello, senza IMR.
- `imr-opus`, `imr-haiku`: la stessa sessione con il plugin.
- `imr-cli`: `imr.py run`, un processo per task.

| setup | passed | USD for 7 tasks (min-max) | vs opus | output tok | all tokens | seconds |
|---|---|---|---|---|---|---|
| opus | 21/21 | $0.537 (0.524-0.552) | +0% | 9107 | 686K | 87 |
| sonnet | 21/21 | $0.273 (0.267-0.284) | -49% | 9676 | 812K | 75 |
| haiku | 21/21 | $0.019 (0.016-0.021) | -96% | 9192 | 950K | 51 |
| imr-opus | 21/21 | $0.491 (0.467-0.525) | -9% | 71924 | 997K | 288 |
| imr-haiku | 21/21 | $0.165 (0.156-0.184) | -69% | 18734 | 767K | 118 |
| imr-cli | 21/21 | $0.136 (0.119-0.144) | -75% | 10901 | 352K | 76 |

| task | opus | sonnet | haiku | imr-opus | imr-haiku | imr-cli |
|---|---|---|---|---|---|---|
| typo (L1) | $0.100 3/3 | $0.054 3/3 | $0.003 3/3 | $0.093 3/3 | $0.003 3/3 | $0.001 3/3 |
| css (L1) | $0.027 3/3 | $0.018 3/3 | $0.001 3/3 | $0.027 3/3 | $0.001 3/3 | $0.001 3/3 |
| coupon (L2) | $0.092 3/3 | $0.034 3/3 | $0.002 3/3 | $0.068 3/3 | $0.003 3/3 | $0.002 3/3 |
| helper (L2) | $0.054 3/3 | $0.024 3/3 | $0.002 3/3 | $0.043 3/3 | $0.003 3/3 | $0.002 3/3 |
| report (L3) | $0.065 3/3 | $0.040 3/3 | $0.004 3/3 | $0.056 3/3 | $0.005 3/3 | $0.003 3/3 |
| sqli (L3) | $0.089 3/3 | $0.046 3/3 | $0.004 3/3 | $0.070 3/3 | $0.004 3/3 | $0.002 3/3 |
| race (L4) | $0.109 3/3 | $0.058 3/3 | $0.003 3/3 | $0.134 3/3 | $0.147 3/3 | $0.125 3/3 |

## Cosa dicono i dati

- **Il risparmio viene dal primo tentativo con Haiku.** Sui task L1-L3 `imr-cli` costa $0.011 contro $0.428 di Opus (−97%), `imr-haiku` $0.019 (−96%).
- **Il task L4 vale circa il 90% della spesa di `imr-haiku` e `imr-cli`**, perché va direttamente a Opus con effort `xhigh`. Costa anche più della baseline Opus, che usa l'effort predefinito.
- **Da una sessione Opus il vantaggio è piccolo (−9%)**, con più token e tempi più lunghi: Opus spende comunque circa due turni per delegare.
- **Haiku da solo ha superato tutti i 21 controlli e costa meno di IMR.** Su task di questa taglia IMR non migliora la qualità: aggiunge un controllo oggettivo e un'escalation, che qui non sono mai serviti. Se il tuo lavoro è tutto così, usa Haiku.
- **I token non sono i costi.** `imr-cli` usa il 49% di token in meno di Opus; `imr-haiku` ne usa di più (+12%), ma a un prezzo molto inferiore.

## La prima versione costava di più

La prima versione seguiva solo la matrice dei livelli (L2 a Sonnet, L3 a Opus) e delegava verso il basso anche da Opus. Dati in `results-v1-matrix-only.json`:

| setup | v1 | versione attuale |
|---|---|---|
| imr-opus | +11% | −9% |
| imr-haiku | −25% | −69% |
| imr-cli | −33% | −75% |

Da qui le due regole attuali: primo tentativo a Haiku quando esiste un controllo, e nessuna delega verso il basso che non sia un trial.

## Limiti

- Progetto piccolo e 3 ripetizioni: sono indicazioni, non garanzie. Nessun task ha messo in difficoltà Haiku, quindi il benchmark **non misura** quanto IMR protegga la qualità sui task difficili. L'escalation è stata provata a parte, con un controllo costruito per fallire due volte.
- Le baseline e i setup IMR sono stati eseguiti nella stessa giornata ma in momenti diversi.
- Dopo queste misure è cambiata solo la gestione degli agenti finiti in background.
- Un trial ha generato 131K token di output in quasi 6 minuti ($0.067): è incluso, e spiega gran parte dei token di output e del tempo di `imr-opus`.
- I task sono brevi, quindi l'avvio della sessione (circa $0.08 con Opus) pesa sul primo task.
- I token del triage sono inclusi nei costi, ma non nel conteggio dei token di `imr-cli`.

## Ripetere

```bash
python3 benchmark/run.py --reps 3          # circa $6 a listino, circa 8 minuti
python3 benchmark/summary.py
```
