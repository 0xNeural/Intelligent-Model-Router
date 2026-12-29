# Intelligent Model Router (IMR)

Plugin per Claude Code che assegna ogni task al modello Claude più economico in grado di svolgerlo e passa a uno più potente solo quando serve.

> Use the cheapest capable model, escalate only when necessary.

Classificazione, verifica, passaggio di contesto e log girano in script Python locali (hook), fuori dal contesto del modello. Il costo fisso è di circa 150 token per sessione, più una direttiva di circa 100 token quando un task viene delegato.

## Risultati

Sette task reali su un piccolo progetto, 3 ripetizioni, controlli nascosti. Tutti i setup hanno superato 21 controlli su 21.

| Setup | Costo dei 7 task | Rispetto a Opus |
|---|---|---|
| Sessione Opus, senza IMR | $0.537 | |
| Sessione Opus + IMR | $0.491 | −9% |
| Sessione Haiku + IMR | $0.165 | −69% |
| IMR da riga di comando | $0.136 | −75% |
| Sessione Haiku, senza IMR | $0.019 | −96% |

L'ultima riga conta: su task piccoli Haiku da solo basta e costa meno. IMR serve quando il lavoro è misto e vuoi che un controllo fallito, o un task difficile, passi da solo a un modello più potente.

Metodo, dati e limiti: [benchmark/README.md](benchmark/README.md).

## Installazione

Servono Claude Code (provato sulla 2.1.358) e `python3` ≥ 3.9 nel PATH. Nessun'altra dipendenza.

```bash
claude plugin marketplace add 0xNeural/Intelligent-Model-Router
claude plugin install imr@intelligent-model-router
```

Per provarlo da un clone, senza installarlo: `claude --plugin-dir /percorso/Intelligent-Model-Router`.

Poi, in una sessione:

```text
/imr:intelligent-model-router doctor
/imr:intelligent-model-router verify npm test
```

1. **`doctor`** prova ogni modello con una richiesta minima reale (circa $0.02 in tutto) e registra quelli che il tuo account può usare. Fable non viene mai usato finché `doctor` non lo conferma.
2. **`verify`** imposta il comando di controllo del progetto corrente. **È il passo che conta di più**: senza un controllo oggettivo IMR non può affidare un task a Haiku e accorgersi se sbaglia, quindi segue solo la matrice dei livelli.

Il comando deve essere verde prima di iniziare e abbastanza rapido: viene eseguito dopo ogni task delegato. Se è già rosso per altri motivi provoca escalation inutili, comunque limitate.

## Come usarlo

| Modo | Come | Quando |
|---|---|---|
| Sessione economica (consigliato) | `claude --model haiku`, poi lavori normalmente | Uso interattivo |
| CLI | `python3 imr.py run "task" --verify "npm test"` | Task autonomi, script, CI: il risparmio maggiore |
| Sessione Opus | `claude --model opus` | Se vuoi Opus come interlocutore: il risparmio è piccolo |

- `imr:1` … `imr:4` in un messaggio forza il livello; `imr:off` salta il routing.
- `/imr:intelligent-model-router report` mostra modelli, token, costi ed escalation.
- `python3 imr.py classify "testo"` mostra la decisione senza eseguire nulla.

## Come funziona

```text
richiesta -> classificatore -> router -> modello economico -> controllo oggettivo -> fine
             (regole locali,             (subagent o             | fallito
              Haiku se incerte)           claude -p)             v
                                                  1 nuovo tentativo, poi livello superiore + handoff
```

| Livello | Modello | Effort |
|---|---|---|
| trial (L2-L3 con controllo) | haiku | medium |
| L1 simple | haiku | low |
| L2 standard | sonnet | medium |
| L3 complex | opus | medium |
| L4 expert | fable se disponibile, altrimenti opus | xhigh |

- **Trial**: con un controllo impostato, i task L2 e L3 partono da Haiku. Se fallisce, si va direttamente al livello classificato. I task L4 sono esclusi perché i bug difficili da riprodurre sono proprio quelli che i test non vedono.
- **Escalation**: scatta se il controllo fallisce due volte, se l'agente dichiara `STATUS: blocked` o se esaurisce i turni. Non scatta per errori di rete, limiti d'uso o permessi, che un modello più potente non risolve. Limiti: 1 nuovo tentativo per livello, 2 escalation, 10 $ per task.
- **Handoff**: riassunto di circa 600 token (obiettivo, file, tentativi, errori, stato, prossimo passo) consegnato al modello successivo.
- **Budget**: negli agenti IMR un hook blocca la lettura intera dei file oltre 60 KB e le letture oltre il budget del livello.

| Modulo | Compito |
|---|---|
| `imr/classifier.py` | Classificatore dei task |
| `imr/router.py` | Livello → modello, convenienza della delega, costi |
| `imr/optimizer.py` | Token Optimizer e budget |
| `imr/context.py` | Context Manager e handoff |
| `imr/escalation.py` | Escalation Engine e controllo |
| `imr/config.py` | Configuration Manager |
| `imr/log.py` | Log e report |
| `imr/hooks.py`, `imr/runner.py`, `imr/cli.py` | Collegamento a Claude Code, esecuzione via CLI, comandi |

## Configurazione

Scrivi solo i valori da cambiare; i predefiniti sono in [`config/default.json`](config/default.json).

- **Utente**: `~/.claude/imr/config.json`
- **Progetto**: `.claude/imr.json`. Per sicurezza qui `verify` e `cli` sono ignorati: un repository clonato non deve poter eseguire comandi.

```json
{
  "mode": "auto",
  "trial": { "max_level": 3 },
  "levels": { "3": { "models": ["sonnet"] } },
  "escalation": { "max_escalations": 1 },
  "keywords": { "3": ["fatturazione"] }
}
```

| Chiave | Significato |
|---|---|
| `mode` | `auto`, `manual` (solo con `/imr:intelligent-model-router <task>`), `off` |
| `trial.max_level` | `4` prova Haiku anche sui task expert, `0` disattiva il trial |
| `levels.N.models` | Candidati in ordine di preferenza. Nelle sessioni solo alias (`haiku`, `sonnet`, `opus`, `fable`) |
| `levels.N.effort`, `max_turns` | Valgono per la CLI. Nelle sessioni contano i file in `agents/` |
| `levels.N.budget_tokens`, `max_usd` | Budget di lettura nelle sessioni, tetto di spesa per tentativo nella CLI |
| `triage.model` | Modello che classifica i casi incerti (circa $0.0003 e 1,2 s); `null` lo disattiva |

Il log resta in locale in `~/.claude/imr/log.jsonl` e contiene i primi 160 caratteri di ogni richiesta (`log.task_chars`; `0` per non registrarli).

## Limiti di Claude Code

- **Né una skill né un hook possono cambiare il modello della sessione.** Il campo `model` di una skill vale al massimo per il turno in cui la lanci. IMR usa quindi subagent con un proprio modello, oppure processi `claude -p --model`. Il modello realmente usato viene letto dal transcript.
- **La sessione ha comunque un costo.** Delegare occupa circa due turni del modello di sessione. Per questo, da una sessione potente, IMR delega verso il basso solo i trial.
- **Al primo messaggio il modello di sessione può non essere noto** agli hook: in quel caso la direttiva dice al modello di procedere da solo se è già adeguato.
- **I subagent non vedono la conversazione.** Se il task dipende da quanto già detto, il modello di sessione lo svolge da sé.
- **I controlli automatici valgono solo per il lavoro delegato**, non per quello svolto direttamente dalla sessione.

## Test

```bash
python3 -m unittest discover tests      # senza chiamate ai modelli
python3 tests/accuracy.py --triage      # classificatore, circa $0.01
python3 benchmark/run.py                # benchmark reale, circa $6 a listino
```

Su 30 richieste mai usate per scrivere le regole, il classificatore indovina il livello esatto nel 63% dei casi con le sole regole e nell'80% con il triage; con il triage gli altri casi sono sbagliati di un solo livello. Le etichette sono state assegnate da chi ha scritto il classificatore.
