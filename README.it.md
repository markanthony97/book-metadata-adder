# Telegram Book Downloader

Un downloader robusto e concorrente per libri PDF ed EPUB da canali Telegram con arricchimento metadati opzionale.

[🇬🇧 English Version](README.md)

## Caratteristiche

- 📥 **Download Concorrenti**: Scarica fino a 5 file contemporaneamente
- 📚 **Arricchimento Metadati**: Recupera automaticamente informazioni sui libri e copertine da OpenLibrary e Google Books
- 🔄 **Ripresa Intelligente**: Download basato su checkpoint - riprende da dove hai interrotto
- 🛡️ **Recupero Automatico**: Gestisce automaticamente problemi di connessione ed errori di sessione
- ⚡ **Elaborazione Metadati Veloce**: Elabora file esistenti con miglioramento di velocità 10x
- 🎯 **Operazioni Selettive**: Forza ri-download, verifica hash o salta file esistenti
- 📊 **Tracciamento Progresso**: Barre di progresso in tempo reale e logging dettagliato

## Requisiti

- Python 3.10 o superiore
- Credenziali API di Telegram (API ID e Hash)
- Connessione Internet

## Installazione

1. **Clona o scarica questo repository**

2. **Installa le dipendenze**:
```bash
pip install telethon tqdm requests pytz
```

3. **Ottieni le credenziali API di Telegram**:
   - Visita https://my.telegram.org
   - Accedi con il tuo numero di telefono
   - Vai su "API development tools"
   - Crea un'applicazione
   - Annota il tuo `API_ID` e `API_HASH`

## Configurazione

Crea un file `telegram.conf` nella directory del progetto:

```ini
[DEFAULT]
API_ID=12345678
API_HASH=tuo_api_hash_qui
CHANNEL_NAME=nome_tuo_canale
```

Sostituisci con i tuoi valori effettivi:
- `API_ID`: L'ID numerico da my.telegram.org
- `API_HASH`: La stringa hash da my.telegram.org
- `CHANNEL_NAME`: Il canale Telegram da cui scaricare (es., `@canalelibri`)

**Esempio**: Vedi `telegram_example.conf` per un template.

## Utilizzo

### 1. Scansiona un Canale

Controlla quanti file sono disponibili e stima la dimensione totale:

```bash
python main.py scan
```

### 2. Scarica Libri

**Download base** (1 file alla volta):
```bash
python main.py download
```

**Download veloce** (3 file contemporaneamente):
```bash
python main.py download --concurrency 3
```

**Download con metadati** (info libro + copertine):
```bash
python main.py download --metadata --concurrency 3
```

**Ascolta nuovi file** (resta in esecuzione):
```bash
python main.py download --listen
```

### 3. Arricchisci File Esistenti

Aggiungi metadati ai file già scaricati:

```bash
python main.py metadata --source-dir downloads
```

Elaborazione veloce (20 file alla volta):
```bash
python main.py metadata --source-dir downloads --concurrency 20
```

## Riferimento Comandi

### Modalità Download

```bash
python main.py download [OPZIONI]
```

**Opzioni**:
- `--save-dir DIR`: Directory di download (default: `downloads`)
- `--concurrency N`: Numero di download concorrenti (1-5, default: 1)
- `--metadata`: Recupera metadati e copertine dei libri
- `--listen`: Continua l'esecuzione e scarica nuovi file quando appaiono
- `--force`: Ri-scarica i file anche se esistono
- `--rescan`: Ignora il checkpoint e scansiona l'intera cronologia del canale
- `--verify-hash`: Calcola l'hash SHA256 per la verifica dell'integrità
- `--channel NOME`: Sovrascrive il canale dal file di configurazione

**Esempi**:

```bash
# Download veloce con metadati
python main.py download --concurrency 5 --metadata

# Forza il ri-download di tutto
python main.py download --force --rescan

# Scarica da un canale diverso
python main.py download --channel @altrocanale
```

### Modalità Metadata

```bash
python main.py metadata [OPZIONI]
```

**Opzioni**:
- `--source-dir DIR`: Directory con file PDF/EPUB (default: `downloads`)
- `--output FILE`: File manifest di output (default: `manifest.json`)
- `--concurrency N`: Recuperi metadati concorrenti (default: 10)

**Esempi**:

```bash
# Elabora tutti i libri in una cartella
python main.py metadata --source-dir /percorso/ai/libri

# Elaborazione conservativa (meno chiamate API)
python main.py metadata --concurrency 5
```

### Modalità Scan

```bash
python main.py scan [OPZIONI]
```

**Opzioni**:
- `--channel NOME`: Sovrascrive il canale dal file di configurazione

## Come Funziona

### Flusso di Download

1. **Si connette** a Telegram usando le tue credenziali
2. **Scansiona** il canale per file PDF/EPUB
3. **Scarica** file contemporaneamente (rispettando il limite)
4. **Salva checkpoint** dopo ogni file (sicuro per l'interruzione)
5. **Recupera metadati** (se `--metadata` è abilitato)
6. **Aggiorna manifest** con informazioni sul file

### Arricchimento Metadati

Quando abilitato, per ogni libro:
1. Estrae il titolo dal nome del file
2. Interroga l'API OpenLibrary (fonte primaria)
3. Ricorre all'API Google Books se necessario
4. Salva i metadati come `{nomefile}.json`
5. Scarica la copertina come `{nomefile}_cover.jpg`

### Struttura File

```
downloads/
├── manifest.json              # Checkpoint e indice file
├── libro1.pdf
├── libro1.json                # Metadati (se usato --metadata)
├── libro1_cover.jpg           # Copertina (se disponibile)
├── libro2.epub
├── libro2.json
└── libro2_cover.jpg
```

## Funzionalità Avanzate

### Ripresa Download

Il downloader salva automaticamente il progresso in `manifest.json`. Se interrotto:
- ✅ Esegui semplicemente lo stesso comando di nuovo
- ✅ I file già scaricati vengono saltati
- ✅ I download riprendono dall'ultimo checkpoint

### Operazioni Concorrenti

**Limiti di concorrenza** (per stabilità):
- Download: Max 5 concorrenti (limitazione API Telegram)
- Metadati: Max 10 concorrenti (limitazione rate API)

**Esempio prestazioni** (100 libri):
- Sequenziale: ~5 minuti
- Concorrente (10): ~30 secondi

### Gestione Sessione

La prima esecuzione chiederà il tuo numero di telefono e codice di verifica. La sessione viene salvata localmente e riutilizzata per esecuzioni future.

**File di sessione** (gestiti automaticamente):
- `downloader.session`: Operazioni di download
- `scan_session.session`: Operazioni di scansione

## Scorciatoie da Tastiera

- **Ctrl+C**: Arresto graduale
  - Completa i download in corso
  - Salva il manifest
  - Uscita pulita

## Risoluzione Problemi

### "Config file not found"
Crea `telegram.conf` con le tue credenziali API (vedi sezione Configurazione).

### "Session corrupted" o problemi di login
Elimina i file di sessione ed esegui di nuovo:
```bash
rm *.session
python main.py download
```

### I download sono lenti
Prova ad aumentare la concorrenza:
```bash
python main.py download --concurrency 3
```

### "Rate limit" o errori API
Riduci la concorrenza o aspetta qualche minuto:
```bash
python main.py download --concurrency 1
```

### I file sono corrotti
Usa la verifica hash:
```bash
python main.py download --verify-hash
```

## Suggerimenti Prestazioni

**Per download veloci**:
```bash
python main.py download --concurrency 5
```

**Per affidabilità** (connessioni instabili):
```bash
python main.py download --concurrency 1 --verify-hash
```

**Per metadati completi**:
```bash
# Opzione 1: Durante il download (più lento)
python main.py download --metadata --concurrency 3

# Opzione 2: Dopo il download (tempo totale più veloce)
python main.py download --concurrency 5
python main.py metadata --concurrency 20
```

## Note sulla Sicurezza

- Le credenziali API sono memorizzate in `telegram.conf` - mantieni questo file privato
- I file di sessione contengono dati di autenticazione - non condividerli
- Lo strumento scarica solamente, non carica mai o modifica il contenuto del canale
- Tutte le operazioni sono di sola lettura dal punto di vista di Telegram

## Licenza

Questo progetto è fornito così com'è per uso personale.

## Disclaimer

Questo strumento è fornito solo per scopi educativi e uso personale. È stato sviluppato con supporto di IA generativa, e per questo l'autore non assicura una funzionalità totalmente affidabile. L'autore inoltre non si assume alcuna responsabilità per l'uso di questo software o per qualsiasi conseguenza derivante dal suo utilizzo. Gli utenti sono gli unici responsabili di:

- Assicurarsi di avere il diritto legale di scaricare contenuti da qualsiasi canale Telegram
- Rispettare le leggi sul copyright nella propria giurisdizione
- Rispettare i Termini di Servizio di Telegram
- Qualsiasi contenuto scaricato utilizzando questo strumento

Lo strumento in sé è un'utilità neutra per scaricare file da canali Telegram a cui si ha accesso. Non aggira alcuna misura di sicurezza o restrizione di accesso. Utilizzalo in modo responsabile ed etico.

## Supporto

Per problemi o domande:
1. Controlla la sezione risoluzione problemi sopra
2. Rivedi gli esempi di comandi
3. Assicurati che il tuo `telegram.conf` sia configurato correttamente
4. Verifica di avere una connessione internet stabile
